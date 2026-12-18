## Copyright (C) 2026 Thawirasm Jungrungrueang, TrimLAB, Prince of Songkla University
## SPDX-License-Identifier: GPL-3.0-or-later
##
## [B, A] = yulewalk (NA, F, M)
## [B, A] = yulewalk (NA, F, M, NPT)
##
## Design a recursive (IIR) filter B(z)/A(z) of order NA whose magnitude
## response approximates a piecewise-linear target.  F holds frequencies
## normalised to the Nyquist frequency (0 to 1: it starts at 0, ends at 1
## and never decreases; a frequency given twice marks a step) and M the
## magnitude wanted at each of them.  NPT is the number of grid intervals
## between 0 and Nyquist on which the target is sampled (default 512).
## B and A are row vectors of length NA+1 with A(1) = 1.
##
## Method: the modified Yule-Walker method of ARMA spectral estimation
## (B. Friedlander and B. Porat, "The modified Yule-Walker method of ARMA
## spectral estimation", IEEE Trans. Aerosp. Electron. Syst. AES-20(2):
## 158-173, 1984), applied to the target power spectrum M.^2:
##
##   1. The target magnitude is sampled on NPT+1 points from 0 to Nyquist
##      (each segment of F filled by linear interpolation; steps are eased
##      over a few grid points) and squared; its inverse FFT gives the
##      autocorrelation sequence of the desired response.
##   2. The autocorrelation is tapered with the decaying half of a Hamming
##      window, 4*NA lags long.
##   3. Denominator: the overdetermined modified Yule-Walker equations
##      (the AR recursion at lags NA+1 and above, where the MA part of an
##      ARMA(NA,NA) model no longer contributes) are solved by least squares.
##   4. Numerator: additive decomposition of the spectrum into a causal part
##      and its mirror image, S = Q/A + conj(Q/A).  Q is fitted by least
##      squares so that the impulse response of Q/A matches the causal half
##      of the tapered autocorrelation (lag 0 halved).  The numerator power
##      |B|^2 = S |A|^2 = 2 Re(Q conj(A)) is then factored into its
##      minimum-phase spectral factor with the real cepstrum.
##
## Written from the paper alone, without reference to any other
## implementation (clean room, 2026-12-18).  Checked against the filters
## clean_rawdata's asr_calibrate precomputes (its design call at 100, 128,
## 256, 300, 500 and 512 Hz: coefficients within 1e-10); at 200 Hz the
## numerator differs by 6e-5 (|H| within 1e-3: the fitted numerator power dips
## below zero inside the 8 Hz notch there, and its magnitude is used).  The
## taper length 4*NA and the easing of steps are MeegXer's choices; the
## reference checks them only at NA = 8, without steps.

function [b, a] = yulewalk (na, f, m, npt)

  if (nargin < 3 || nargin > 4)
    print_usage ();
  endif
  if (nargin < 4 || isempty (npt))
    npt = 512;
  endif

  ## --- input checks -------------------------------------------------------
  if (! (isscalar (na) && isreal (na) && na == fix (na) && na >= 1))
    error ("yulewalk: NA must be a positive integer");
  endif
  if (! (isvector (f) && isvector (m) && isreal (f) && isreal (m)))
    error ("yulewalk: F and M must be real vectors");
  endif
  f = f(:).';
  m = m(:).';
  if (numel (f) != numel (m))
    error ("yulewalk: F and M must have the same length");
  endif
  if (numel (f) < 2)
    error ("yulewalk: F and M need at least two points (0 and 1)");
  endif
  if (f(1) != 0)
    error ("yulewalk: F must start at 0");
  endif
  if (f(end) != 1)
    error ("yulewalk: F must end at 1 (the Nyquist frequency)");
  endif
  if (any (diff (f) < 0))
    error ("yulewalk: F must be non-decreasing");
  endif
  if (any (! isfinite (m)) || any (m < 0))
    error ("yulewalk: M must hold finite, non-negative magnitudes");
  endif
  if (! (isscalar (npt) && npt == fix (npt) && npt >= 4 * na))
    error ("yulewalk: NPT must be an integer of at least 4*NA");
  endif

  ## --- 1. target power on the grid and its autocorrelation ----------------
  n = npt + 1;                         # grid points 0 .. Nyquist
  pos = floor (f * n);                 # first grid index of each breakpoint
  H = repmat (m(end), 1, n);
  steps = [];
  for j = 1:numel (f) - 1
    first = pos(j);
    last = min (pos(j+1) - 1, n - 1);
    if (last > first)
      H(first+1:last+1) = m(j) + (0:last-first) / (last-first) * (m(j+1) - m(j));
    elseif (last == first)
      H(first+1) = m(j);
    endif
    if (j > 1 && f(j) == f(j-1))
      steps(end+1) = pos(j);
    endif
  endfor
  ## Ease each step over a short linear transition so that the sampled
  ## target has no jump; the width is a small fixed share of the grid.
  half = max (1, round (npt / 128));
  for c = steps
    lo = max (c - half, 1);
    hi = min (c + half - 1, n - 2);
    if (hi >= lo)
      H(lo+1:hi+1) = H(lo) + (1:hi-lo+1) / (hi-lo+2) * (H(hi+2) - H(lo));
    endif
  endfor
  P = H .^ 2;
  r = real (ifft ([P, P(end-1:-1:2)]));     # 2*npt points, even spectrum

  ## --- 2. taper ----------------------------------------------------------
  L = 4 * na;
  taper = 0.54 + 0.46 * cos (pi * (0:L-1) / (L-1));
  rw = r(1:L) .* taper;

  ## --- 3. denominator: modified Yule-Walker equations, least squares ------
  ##   sum_{i=0}^{na} a_i rw(k-i) = 0  for k = na+1 .. L-1, with a_0 = 1
  R = toeplitz (rw(na+1:L-1), rw(na+1:-1:2));
  a = [1, (R \ (-rw(na+2:L).')).'];

  ## --- 4. numerator: additive decomposition, spectral factorisation -------
  causal = rw;
  causal(1) = causal(1) / 2;
  G = zeros (L, na + 1);               # impulse responses of z^-i / A(z)
  for i = 1:na+1
    e = zeros (1, L);
    e(i) = 1;
    G(:,i) = filter (1, a, e).';
  endfor
  q = (G \ causal.').';

  nf = 2 * npt;
  Af = fft (a, nf);
  Bpow = 2 * real (fft (q, nf) ./ Af) .* abs (Af) .^ 2;   # |B|^2 on the grid
  ## A power cannot be negative; where the fitted decomposition dips below
  ## zero its magnitude is used.
  Bpow = abs (Bpow);
  Bpow(Bpow == 0) = realmin;
  c = real (ifft (log (Bpow) / 2));    # real cepstrum of |B|
  c = [c(1), 2 * c(2:npt), c(npt+1), zeros(1, npt - 1)];   # minimum phase
  h = real (ifft (exp (fft (c))));
  b = h(1:na+1);

endfunction

%!test
%! [b, a] = yulewalk (4, [0 0.3 0.4 1], [1 1 0 0]);
%! assert (size (b), [1 5]);
%! assert (size (a), [1 5]);
%! assert (a(1), 1);
%! assert (all (abs (roots (a)) < 1));

%!error <start at 0> yulewalk (4, [0.1 1], [1 1])
%!error <end at 1> yulewalk (4, [0 0.9], [1 1])
%!error <non-decreasing> yulewalk (4, [0 0.5 0.4 1], [1 1 1 1])
%!error <same length> yulewalk (4, [0 1], [1 1 1])
