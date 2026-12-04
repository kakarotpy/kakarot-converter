import colorsys
import json
import math
import re
from pathlib import Path
from PIL import Image, ImageColor, ImageOps


def _error(message):
    from .extended import ExtendedError
    raise ExtendedError(message)


def _values(raw, count, ranges):
    if isinstance(raw, dict):
        raw = raw.get('values')
    if not isinstance(raw, (tuple, list)) or len(raw) != count:
        _error(f'Provide an array of {count} numeric channels')
    if any(not isinstance(value, (float, int)) or not math.isfinite(value) or not low <= value <= high for value, (low, high) in zip(raw, ranges)):
        _error('Color channel is outside the documented range')
    return list(raw)


def _linear(value):
    return value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4


def _gamma(value):
    return 12.92 * value if value <= .0031308 else 1.055 * value ** (1 / 2.4) - .055


def _rgb(raw, source):
    alpha = 1
    if source in ('hex', 'css'):
        try:
            if source == 'hex' and not re.fullmatch(r'#[\da-fA-F]{3,4}|#[\da-fA-F]{6}|#[\da-fA-F]{8}', raw):
                _error('HEX colors must use #RGB, #RGBA, #RRGGBB or #RRGGBBAA')
            value = ImageColor.getcolor(raw, 'RGBA')
        except (ValueError, TypeError):
            _error('CSS color is invalid; supported syntax includes names, HEX, rgb(), hsl() and hsv()')
        return [v / 255 for v in value[:3]], value[3] / 255, False
    if source in ('rgb', 'rgba'):
        values = _values(raw, 4 if source == 'rgba' else 3, [(0, 255)] * 3 + ([(0, 1)] if source == 'rgba' else []))
        return [v / 255 for v in values[:3]], values[3] if len(values) == 4 else 1, False
    if source in ('hsl', 'hsla', 'hsv'):
        values = _values(raw, 4 if source == 'hsla' else 3, [(0, 360), (0, 100), (0, 100)] + ([(0, 1)] if source == 'hsla' else []))
        h, s, last = values[:3]
        rgb = colorsys.hsv_to_rgb(h / 360, s / 100, last / 100) if source == 'hsv' else colorsys.hls_to_rgb(h / 360, last / 100, s / 100)
        return rgb, values[3] if len(values) == 4 else 1, False
    if source == 'cmyk':
        c, m, y, k = _values(raw, 4, [(0, 100)] * 4)
        return [(1 - v / 100) * (1 - k / 100) for v in (c, m, y)], 1, False
    if source == 'lab':
        l, a, b = _values(raw, 3, [(0, 100), (-160, 160), (-160, 160)])
        fy = (l + 16) / 116
        def inv(v):
            return v ** 3 if v > 6 / 29 else 3 * (6 / 29) ** 2 * (v - 4 / 29)
        x, y, z = [v * white for v, white in zip(map(inv, (fy + a / 500, fy, fy - b / 200)), (.95047, 1, 1.08883))]
        rgb = list(map(_gamma, (3.2404542*x - 1.5371385*y - .4985314*z, -.969266*x + 1.8760108*y + .041556*z, .0556434*x - .2040259*y + 1.0572252*z)))
        clipped = any(v < -.00001 or v > 1.00001 for v in rgb)
        return [min(1, max(0, v)) for v in rgb], 1, clipped
    _error('Unsupported source color space')


def _lab(rgb):
    r, g, b = map(_linear, rgb)
    x, y, z = (.4124564*r + .3575761*g + .1804375*b, .2126729*r + .7151522*g + .072175*b, .0193339*r + .119192*g + .9503041*b)
    def f(v):
        return v ** (1 / 3) if v > (6 / 29) ** 3 else v / (3 * (6 / 29) ** 2) + 4 / 29
    fx, fy, fz = map(f, (x/.95047, y, z/1.08883))
    return [116*fy-16, 500*(fx-fy), 200*(fy-fz)]


def _all(rgb, alpha):
    h, l, s = colorsys.rgb_to_hls(*rgb)
    hv, sv, v = colorsys.rgb_to_hsv(*rgb)
    k = 1 - max(rgb)
    cmyk = [0, 0, 0, 100] if k == 1 else [(1 - channel - k) / (1 - k) * 100 for channel in rgb] + [k * 100]
    return {'hex': '#' + ''.join(f'{round(v*255):02X}' for v in rgb) + (f'{round(alpha*255):02X}' if alpha != 1 else ''), 'rgb': [round(v*255) for v in rgb], 'alpha': alpha, 'hsl': [h*360, s*100, l*100], 'hsv': [hv*360, sv*100, v*100], 'cmyk': cmyk, 'lab': _lab(rgb)}


def convert(files, dst, output_format, options, names, identifier):
    if identifier == 'image-palette':
        with Image.open(files[0]) as image:
            image = ImageOps.exif_transpose(image).convert('RGBA')
            image.thumbnail((256, 256))
            background = Image.new('RGBA', image.size, 'white')
            background.alpha_composite(image)
            quantized = background.convert('RGB').quantize(colors=max(2, min(32, int(options.get('count', 6)))))
            palette = quantized.getpalette()
            colors = sorted(quantized.getcolors(), reverse=True)
            data = {'colors': [{'hex': '#'+bytes(palette[index*3:index*3+3]).hex().upper(), 'fraction': count/(image.width*image.height)} for count,index in colors], 'assumptions': 'Decoded sRGB pixels; transparent pixels composited over white; no ICC conversion.'}
    else:
        text = Path(files[0]).read_text(encoding='utf-8-sig').strip()
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            raw = text
        if identifier in ('color-contrast', 'color-inspect', 'palette-generate', 'gradient-css'):
            source = options.get('space', 'hex')
        else:
            source = identifier.split('-to-', 1)[0]
            if source == 'css-color': source = 'css'
        if identifier == 'gradient-css':
            if not isinstance(raw, list) or not 2 <= len(raw) <= 32:
                _error('A gradient needs an array of two to thirty-two CSS colors')
            colors = [_all(*_rgb(value, 'css')[:2])['hex'] for value in raw]
            angle = float(options.get('angle', 90))
            if not math.isfinite(angle): _error('Gradient angle must be finite')
            Path(dst).write_text('background: linear-gradient('+str(angle)+'deg, '+', '.join(colors)+');\n', encoding='utf-8')
            return
        rgb, alpha, clipped = _rgb(raw, source)
        data = _all(rgb, alpha)
        data['assumptions'] = 'sRGB IEC 61966-2-1; CIELAB D65/2 degree; CMYK uses an unprofiled arithmetic approximation.'
        data['out_of_gamut_clipped'] = clipped
        if identifier == 'color-contrast':
            if alpha != 1: _error('Contrast requires opaque colors; composite transparency explicitly first')
            luminance = sum(weight * _linear(v) for weight, v in zip((.2126, .7152, .0722), rgb))
            other, a, _ = _rgb(options.get('background', '#ffffff'), 'css')
            if a != 1: _error('Contrast background must be opaque')
            other_l = sum(weight * _linear(v) for weight, v in zip((.2126, .7152, .0722), other))
            ratio = (max(luminance, other_l) + .05) / (min(luminance, other_l) + .05)
            data.update({'relative_luminance_srgb_d65': luminance, 'contrast_ratio': ratio, 'contrast_against_white': 1.05/(luminance+.05), 'contrast_against_black': (luminance+.05)/.05, 'wcag_aa_normal': ratio >= 4.5, 'wcag_aaa_normal': ratio >= 7})
        if identifier == 'palette-generate':
            h, l, s = colorsys.rgb_to_hls(*rgb)
            count = max(2, min(32, int(options.get('count', 5))))
            data['palette'] = [_all(colorsys.hls_to_rgb((h+i/count)%1, l, s), alpha)['hex'] for i in range(count)]
    Path(dst).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def register_tools(register, by_id):
    for key in ('hex-to-rgb','hex-to-hsl','hex-to-cmyk','color-contrast'):
        by_id[key]['handler'] = convert
    for source, target in (('rgb','hex'),('rgb','hsl'),('hsl','rgb'),('cmyk','hex'),('rgb','cmyk'),('cmyk','rgb'),('lab','rgb'),('rgb','lab'),('hsv','rgb'),('rgb','hsv'),('css-color','hex'),('rgba','hex'),('hsla','rgb')):
        register(f'{source}-to-{target}', f'{source.upper()} to {target.upper()}', 'Color tools', ('txt','json'), ('json',), 'Convert color channels using sRGB and D65; CMYK is an unprofiled approximation. Input is a channel array, HEX or CSS color.', convert, max_size=1)
    for key, name, outputs, opts in (('color-inspect','Color format inspector',('json',),('space',)),('palette-generate','Color palette generator',('json',),('space','count')),('gradient-css','Gradient CSS generator',('css',),('angle',))):
        register(key,name,'Color tools',('txt','json'),outputs,'Inspect or generate sRGB design colors from actual input values.',convert,options=opts,max_size=1)
    register('image-palette','Extract image palette','Color tools',('png','jpg','webp','gif','bmp','tiff'),('json',),'Extract a quantized palette from a bounded image sample.',convert,packages=('PIL',),options=('count',),max_size=50)
    by_id['color-contrast']['options'] = ['background','space']
