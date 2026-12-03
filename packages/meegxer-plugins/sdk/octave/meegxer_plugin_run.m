## -*- texinfo -*-
## MeegXer plugin SDK for GNU Octave (protocol meegxer.plugin/0.2, spec 0.2.x).
##
## meegxer_plugin_run (MANIFEST, FIT_FN, TRANSFORM_FN, FLUSH_FN)
##
## Serves the MeegXer plugin protocol on stdin/stdout (spec/plugin-protocol.md).
## MANIFEST is a struct following manifest.schema.json. FIT_FN is [] or
##   model = fit_fn (data, info, params)
## (with fit_events in the manifest, INFO.events holds the calibration's events)
## TRANSFORM_FN is
##   [data, state, events] = transform_fn (data, info, model, state, params)
## or, for a plugin whose output lags its input (look-ahead),
##   [data, state, events, first] = transform_fn (...)
## where FIRST is the sample index of the first output sample (output may have
## fewer samples than the input). FLUSH_FN (optional) returns what such a plugin
## still holds at the end of the stream:
##   [data, state, events, first] = flush_fn (info, model, state, params)
## DATA is double (n_channels x n_samples) in volts. STATE is [] on the first block;
## keep everything that must survive between blocks in STATE (the host owns it).
## EVENTS is a cell array of structs with fields sample_index, label (and optionally
## duration, payload). The protocol goes to stdout, or to file descriptor N when
## the environment sets MEEGXER_PROTOCOL_FD=N. Plugins that call libraries which
## print (e.g. EEGLAB) should start Octave as
##   sh -c 'exec 3>&1 1>&2; MEEGXER_PROTOCOL_FD=3 exec octave-cli ...'
## so the protocol keeps the original stdout and every print goes to stderr.
function meegxer_plugin_run (manifest, fit_fn, transform_fn, flush_fn)
  if (nargin < 4)
    flush_fn = [];
  endif
  lagging = abs (nargout (transform_fn)) >= 4;
  global MX_OUT;
  MX_OUT = stdout;
  fd = getenv ("MEEGXER_PROTOCOL_FD");
  if (! isempty (fd))
    MX_OUT = fopen (["/dev/fd/" fd], "w");
    if (MX_OUT < 0)
      error ("meegxer_plugin: cannot open protocol descriptor %s", fd);
    endif
  endif
  models = struct ();
  while true
    [header, arrays, ok] = mx_read_frame ();
    if (! ok)
      return;
    endif
    rid = header.id;
    try
      switch (header.type)
        case "hello"
          refusal = mx_refuse_host (header);
          if (! isempty (refusal))
            mx_write_frame (struct ("type", "error", "id", rid,
                                    "error", "unsupported_version",
                                    "message", refusal), {});
            return;
          endif
          mx_write_frame (struct ("type", "hello", "id", rid,
                                  "spec_version", MX_SPEC_VERSION (),
                                  "manifest", manifest,
                                  "sdk", ["meegxer-octave/" MX_SPEC_VERSION()]), {});
        case "shutdown"
          mx_write_frame (struct ("type", "ok", "id", rid), {});
          return;
        case "load_model"
          models.(mx_key (header.model_id)) = mx_from_wire (header.model, arrays);
          mx_write_frame (struct ("type", "ok", "id", rid), {});
        case "fit"
          info = mx_info (header);
          if (isfield (header, "events"))  # labelled trials (spec 0.2.16)
            info.events = header.events;
          endif
          model = fit_fn (double (arrays.data), info, header.params);
          out = {};
          [tree, out] = mx_to_wire (model, out, "m");
          mx_write_frame (struct ("type", "model", "id", rid, "model", {tree}), out);
        case "transform"
          model = [];
          if (! isempty (header.model_id))
            key = mx_key (header.model_id);
            if (! isfield (models, key))
              mx_write_frame (struct ("type", "error", "id", rid, "error", "unknown_model",
                                      "message", "model not loaded"), {});
              continue;
            endif
            model = models.(key);
          endif
          state = [];
          if (! isempty (header.state))
            state = mx_from_wire (header.state, arrays);
          endif
          first = header.sample_index;
          if (lagging)
            [data, state, events, first] = transform_fn (double (arrays.data),
                                                         mx_info (header), model,
                                                         state, header.params);
          else
            [data, state, events] = transform_fn (double (arrays.data), mx_info (header),
                                                  model, state, header.params);
          endif
          mx_result (rid, data, state, events, first);
        case "flush"
          info = mx_info (header);
          if (isempty (flush_fn))
            mx_result (rid, zeros (numel (info.ch_labels), 0), struct (), {}, 0);
            continue;
          endif
          model = [];
          if (! isempty (header.model_id))
            model = models.(mx_key (header.model_id));
          endif
          state = [];
          if (! isempty (header.state))
            state = mx_from_wire (header.state, arrays);
          endif
          [data, state, events, first] = flush_fn (info, model, state, header.params);
          mx_result (rid, data, state, events, first);
        otherwise
          mx_write_frame (struct ("type", "error", "id", rid, "error", "bad_request",
                                  "message", ["unknown message type " header.type]), {});
      endswitch
    catch err
      fprintf (stderr, "meegxer_plugin: %s\n", err.message);
      mx_write_frame (struct ("type", "error", "id", rid, "error", "plugin_error",
                              "message", err.message), {});
    end_try_catch
  endwhile
endfunction

function mx_result (rid, data, state, events, first)
  out = {"data", single(data)};
  if (isempty (state))
    state = struct ();
  endif
  [tree, out] = mx_to_wire (state, out, "s");
  mx_write_frame (struct ("type", "result", "id", rid, "state", {tree},
                          "events", {mx_events(events)},
                          "sample_index", mx_int (first)), out);
endfunction

function key = mx_key (model_id)
  key = ["m", regexprep(model_id, "[^A-Za-z0-9]", "")];
  key = key(1:min (end, 60));
endfunction

function v = MX_SPEC_VERSION ()
  v = "0.2.24";  # the spec this SDK speaks (plugin-protocol.md, hello)
endfunction

## The versions that speak to each other: 1.x from 1.0 on, each 0.x minor
## before (spec/README.md); [] for a value that is not a version.
function s = mx_series (version)
  s = [];
  if (! ischar (version))
    return;
  endif
  parts = regexp (version, '^(\d+)\.(\d+)\.(\d+)$', "tokens", "once");
  if (isempty (parts))
    return;
  endif
  major = str2double (parts{1});
  if (major > 0)
    s = [major, 0];
  else
    s = [0, str2double(parts{2})];
  endif
endfunction

## Why this SDK cannot serve the host, or "": a host of an older series than
## the SDK's (a newer host still reads older plugins, and decides itself).
function refusal = mx_refuse_host (header)
  refusal = "";
  if (! isfield (header, "spec_version"))
    return;
  endif
  theirs = mx_series (header.spec_version);
  mine = mx_series (MX_SPEC_VERSION ());
  if (isempty (theirs))
    return;
  endif
  older = theirs(1) < mine(1) || (theirs(1) == mine(1) && theirs(2) < mine(2));
  if (older)
    refusal = sprintf ("this plugin speaks spec %s, newer than the host's %s: update MeegXer",
                       MX_SPEC_VERSION (), header.spec_version);
  endif
endfunction

function info = mx_info (header)
  info = header.info;
  if (ischar (info.ch_labels))
    info.ch_labels = {info.ch_labels};
  endif
  if (isfield (header, "sample_index"))
    info.sample_index = header.sample_index;
    info.timestamp = header.timestamp;
  endif
endfunction

function evs = mx_events (events)
  evs = cell (1, numel (events));
  for i = 1:numel (events)
    e = events{i};
    if (! isfield (e, "duration")) e.duration = 0; endif
    if (! isfield (e, "payload")) e.payload = struct (); endif
    e.sample_index = mx_int (e.sample_index);
    e.duration = mx_int (e.duration);
    evs{i} = e;
  endfor
endfunction

## -- wire format -----------------------------------------------------------------

function bytes = mx_read (n)
  bytes = fread (stdin, n, "uint8=>uint8")';
endfunction

function [header, arrays, ok] = mx_read_frame ()
  header = struct (); arrays = struct (); ok = false;
  magic = mx_read (4);
  if (numel (magic) < 4)
    return;
  endif
  if (! isequal (char (magic), "MXP1"))
    fprintf (stderr, "meegxer_plugin: bad magic\n");
    return;
  endif
  hlen = double (typecast (mx_read (4), "uint32"));
  header = jsondecode (char (mx_read (hlen)));
  plen = double (typecast (mx_read (8), "uint64"));
  payload = mx_read (plen);
  if (isfield (header, "arrays"))
    descs = header.arrays;
    if (! iscell (descs)) descs = num2cell (descs); endif
    for i = 1:numel (descs)
      d = descs{i};
      raw = payload(d.offset + 1 : d.offset + d.nbytes);
      arrays.(d.name) = mx_decode_array (raw, d.dtype, d.shape(:)');
    endfor
    header = rmfield (header, "arrays");
  endif
  ok = true;
endfunction

function arr = mx_decode_array (raw, dtype, shape)
  switch (dtype)
    case "float32", vals = typecast (raw, "single");
    case "float64", vals = typecast (raw, "double");
    case "int32",   vals = typecast (raw, "int32");
    case "int64",   vals = typecast (raw, "int64");
    case "uint8",   vals = raw;
    case "bool",    vals = logical (raw);
    otherwise, error ("unknown dtype %s", dtype);
  endswitch
  if (isempty (shape))
    arr = vals(1);
  elseif (numel (shape) == 1)
    arr = vals(:);
  else
    arr = permute (reshape (vals, fliplr (shape)), numel (shape):-1:1);
  endif
endfunction

function [dtype, raw] = mx_encode_array (arr)
  switch (class (arr))
    case "double",  dtype = "float64";
    case "single",  dtype = "float32";
    case "int32",   dtype = "int32";
    case "int64",   dtype = "int64";
    case "uint8",   dtype = "uint8";
    case "logical", dtype = "bool"; arr = uint8 (arr);
    otherwise, error ("cannot send arrays of class %s", class (arr));
  endswitch
  flat = permute (arr, ndims (arr):-1:1);
  raw = typecast (flat(:)', "uint8");
endfunction

## A whole number to be written as a JSON integer. Octave's jsonencode writes a
## double of 1e6 or more as 1000000.0, a float the host refuses where it needs
## a count or an index, and takes no integer types; so the number goes in as a
## marker that mx_write_frame turns into the plain integer after encoding.
## Anything else is kept as it is (the host refuses a fraction itself).
function v = mx_int (v)
  if (isnumeric (v) && isreal (v) && isscalar (v) && v == fix (v) && isfinite (v))
    v = sprintf ("@@mxint:%d@@", v);
  endif
endfunction

function mx_write_frame (header, arrays)
  descs = {}; payload = uint8 ([]); offset = 0;
  for i = 1:2:numel (arrays)
    [dtype, raw] = mx_encode_array (arrays{i + 1});
    descs{end + 1} = struct ("name", arrays{i}, "dtype", dtype,
                             "shape", {cellfun(@mx_int, num2cell (size (arrays{i + 1})),
                                               "UniformOutput", false)},
                             "offset", mx_int (offset), "nbytes", mx_int (numel (raw)));
    payload = [payload, raw];
    offset += numel (raw);
  endfor
  header.arrays = descs;
  head = uint8 (regexprep (jsonencode (header), '"@@mxint:(-?\d+)@@"', "$1"));
  hlen = typecast (uint32 (numel (head)), "uint8");
  plen = typecast (uint64 (numel (payload)), "uint8");
  global MX_OUT;
  fwrite (MX_OUT, [uint8("MXP1"), hlen, head, plen, payload], "uint8");
  fflush (MX_OUT);
endfunction

function [tree, arrays] = mx_to_wire (value, arrays, prefix)
  if (isstruct (value))
    tree = struct ();
    for f = fieldnames (value)'
      [tree.(f{1}), arrays] = mx_to_wire (value.(f{1}), arrays, prefix);
    endfor
  elseif (iscell (value))
    tree = cell (1, numel (value));
    for i = 1:numel (value)
      [tree{i}, arrays] = mx_to_wire (value{i}, arrays, prefix);
    endfor
  elseif ((isnumeric (value) || islogical (value)) && numel (value) != 1)
    name = sprintf ("%s%d", prefix, numel (arrays) / 2);
    arrays(end + 1:end + 2) = {name, value};
    tree = struct ("mxarray", name);
  elseif (isnumeric (value) && ! isfinite (value))
    if (isnan (value)) s = "nan"; elseif (value > 0) s = "inf"; else s = "-inf"; endif
    tree = struct ("mxfloat", s);
  else
    tree = value;
  endif
endfunction

function value = mx_from_wire (tree, arrays)
  if (isstruct (tree) && numel (tree) == 1)
    names = fieldnames (tree);
    if (isequal (names, {"mxarray"}))
      value = arrays.(tree.mxarray);
    elseif (isequal (names, {"mxfloat"}))
      value = str2double (tree.mxfloat);
    else
      value = struct ();
      for i = 1:numel (names)
        value.(names{i}) = mx_from_wire (tree.(names{i}), arrays);
      endfor
    endif
  elseif (isstruct (tree))
    value = arrayfun (@(t) mx_from_wire (t, arrays), tree, "UniformOutput", false);
  elseif (iscell (tree))
    value = cellfun (@(t) mx_from_wire (t, arrays), tree, "UniformOutput", false);
  else
    value = tree;
  endif
endfunction
