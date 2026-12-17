## Copyright (C) 2026 Thawirasm Jungrungrueang, TrimLAB, Prince of Songkla University
## SPDX-License-Identifier: GPL-3.0-or-later
##
## TF = contains (STR, PATTERN)
## TF = contains (STR, PATTERN, "IgnoreCase", TRUE)
##
## MATLAB's contains in the Octave image: GNU Octave 8.4 has none, and the
## copy in FieldTrip's compat/octave folder fails when both arguments are
## cell arrays of different sizes (ft_senstype, which FieldTrip's
## ft_read_header calls, does that). True where STR (a string, or each string
## of a cell array) holds any of the PATTERN strings.
function tf = contains (str, pattern, varargin)
  ignore = numel (varargin) >= 2 && strcmpi (varargin{1}, "IgnoreCase") ...
           && varargin{2};
  if (ischar (pattern))
    pattern = {pattern};
  endif
  one = ! iscell (str);
  if (one)
    str = {str};
  endif
  if (ignore)
    str = lower (str);
    pattern = lower (pattern);
  endif
  tf = false (size (str));
  for k = 1:numel (pattern)
    tf |= ! cellfun (@isempty, strfind (str, pattern{k}));
  endfor
endfunction
