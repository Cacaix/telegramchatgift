"""Bounded validation for explicitly licensed/fixture visual bytes. No network."""
from __future__ import annotations
import gzip, io, json, math, warnings
from typing import Any
MAX_BYTES = 2 * 1024 * 1024
MAX_JSON = 8 * 1024 * 1024
MAX_DIM = 2048
MAX_FRAMES = 600
SUPPORTED = {'application/x-tgsticker': '.tgs', 'image/png': '.png', 'image/webp': '.webp'}
class ImportFailure(Exception):
    """Public-safe error; message never includes raw API replies, paths or credentials."""
    def __init__(self, code: str):
        super().__init__(code); self.code = code

def require(condition: bool, code: str) -> None:
    if not condition: raise ImportFailure(code)

def _constant(_: str) -> None:
    raise ImportFailure('invalid_lottie_number')

def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        require(key not in out, 'duplicate_lottie_key'); out[key] = value
    return out

def _num(value: Any) -> float:
    require(isinstance(value, (int, float)) and not isinstance(value, bool), 'invalid_lottie_number')
    try: value = float(value)
    except (ValueError, OverflowError): raise ImportFailure('invalid_lottie_number') from None
    require(math.isfinite(value) and abs(value) <= 1e9, 'invalid_lottie_number')
    return value

def _dim(value: Any) -> int:
    num = _num(value)
    require(num.is_integer() and 1 <= num <= MAX_DIM, 'invalid_lottie_dimensions')
    return int(num)

def decode_lottie(data: bytes) -> tuple[bytes, dict[str, Any]]:
    """Validate bounded gzip JSON. Return validated UTF-8 bytes and timeline info."""
    require(isinstance(data, bytes) and 0 < len(data) <= MAX_BYTES, 'asset_size_limit')
    require(data.startswith(b'\x1f\x8b'), 'invalid_tgs_magic')
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data), mode='rb') as stream: raw = stream.read(MAX_JSON + 1)
        require(0 < len(raw) <= MAX_JSON, 'lottie_size_limit')
        obj = json.loads(raw.decode('utf-8'), parse_constant=_constant, object_pairs_hook=_pairs)
    except ImportFailure: raise
    except (OSError, EOFError, ValueError, UnicodeError, RecursionError, OverflowError): raise ImportFailure('invalid_tgs') from None
    require(isinstance(obj, dict), 'invalid_lottie_root')
    w, h = _dim(obj.get('w')), _dim(obj.get('h'))
    fps, ip, op = map(_num, (obj.get('fr'),obj.get('ip'),obj.get('op')))
    frame_count = math.ceil(op-ip)
    require(1 <= fps <= 120 and 0 <= ip < op and 1 <= frame_count <= MAX_FRAMES, 'invalid_lottie_timeline')
    require(isinstance(obj.get('layers'), list) and bool(obj['layers']), 'invalid_lottie_layers')
    require(isinstance(obj.get('assets', []), list), 'invalid_lottie_assets')
    # Stickers use vector layers/precomps only. Deny external images, text, audio,
    # expressions and unsupported layers instead of invoking a generic renderer.
    layer_lists = [obj['layers']]; precomps = {}
    for asset in obj.get('assets', []):
        require(isinstance(asset, dict), 'invalid_lottie_asset')
        require('p' not in asset and 'u' not in asset and 'e' not in asset, 'external_lottie_asset')
        require(isinstance(asset.get('layers'), list), 'unsupported_lottie_asset')
        id_ = asset.get('id'); require(isinstance(id_,str) and 0<len(id_)<=160 and id_ not in precomps,'invalid_precomp_id')
        precomps[id_] = asset['layers']; layer_lists.append(asset['layers'])
    require(sum(len(x) for x in layer_lists) <= 2048, 'lottie_layer_limit')
    for layers in layer_lists:
        for item in layers: require(isinstance(item, dict) and item.get('ty') in (0, 1, 3, 4), 'unsupported_lottie_layer')
    # Precomp references must form a bounded DAG; protect native render from cycles
    # and exponential repeated subtree expansion.
    counts = {}
    def expanded(layers, visiting):
        require(len(visiting)<=32,'lottie_precomp_limit')
        count=0
        for item in layers:
            count += 1
            if item.get('ty')==0:
                ref=item.get('refId')
                require(isinstance(ref,str) and ref in precomps and ref not in visiting,'invalid_precomp_reference')
                if ref not in counts: counts[ref]=expanded(precomps[ref],visiting|{ref})
                count+=counts[ref]
            require(count<=4096,'lottie_precomp_limit')
        return count
    for id_,layers in precomps.items():
        expanded(layers,{id_})
    expanded(obj['layers'],set())
    stack: list[tuple[Any,int]] = [(obj,0)]; nodes = 0
    while stack:
        value, depth = stack.pop(); nodes += 1
        require(nodes <= 500000 and depth <= 64, 'lottie_structure_limit')
        if isinstance(value, dict):
            require(not isinstance(value.get('x'),str) and 'expr' not in value and 'expression' not in value, 'lottie_expression')
            require('fonts' not in value and 'chars' not in value, 'unsupported_lottie_text')
            stack.extend((v,depth+1) for v in value.values())
        elif isinstance(value,list): stack.extend((v,depth+1) for v in value)
        elif isinstance(value,(int,float)) and not isinstance(value,bool): _num(value)
        elif isinstance(value,str): require(len(value)<=16384, 'lottie_string_limit')
    return raw, {'width':w,'height':h,'fps':fps,'frame_count':frame_count,'in_point':ip,'out_point':op}

def validate_media(mime: str, data: bytes) -> dict[str, Any]:
    require(mime in SUPPORTED, 'unsupported_asset_mime')
    require(isinstance(data, bytes) and 0 < len(data) <= MAX_BYTES, 'asset_size_limit')
    if mime == 'application/x-tgsticker':
        _, info = decode_lottie(data); return info
    try: from PIL import Image
    except ImportError: raise ImportFailure('pillow_required') from None
    expected = 'PNG' if mime == 'image/png' else 'WEBP'
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=[expected]) as im:
                require(im.format == expected, 'asset_mime_mismatch')
                w,h=im.size
                require(1<=w<=MAX_DIM and 1<=h<=MAX_DIM, 'asset_dimensions_limit')
                require(getattr(im,'n_frames',1)==1, 'unsupported_animated_raster')
                im.verify()
            with Image.open(io.BytesIO(data),formats=[expected]) as im: im.load()
    except ImportFailure: raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning): raise ImportFailure('invalid_raster_asset') from None
    return {'width':w,'height':h,'fps':0,'frame_count':1}
