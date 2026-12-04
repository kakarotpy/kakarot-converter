import html
import json
from pathlib import Path


def fail(message):
    from .extended import ExtendedError
    raise ExtendedError(message)


def convert(files,dst,output_format,options,names,identifier):
    from fontTools.ttLib import TTFont
    with TTFont(files[0],recalcTimestamp=False) as font:
        if identifier in ('font-preview','font-glyph-preview'):
            from fontTools.pens.svgPathPen import SVGPathPen
            cmap=font.getBestCmap() or {}
            text=str(options.get('text',''.join(chr(key) for key in list(sorted(cmap))[:24])))[:128]
            if not text: fail('Font has no mapped characters')
            glyphs=font.getGlyphSet()
            units=font['head'].unitsPerEm
            x=0
            paths=[]
            for character in text:
                key=cmap.get(ord(character),'.notdef')
                pen=SVGPathPen(glyphs)
                glyphs[key].draw(pen)
                paths.append(f'<path transform="translate({x} 0)" d="{html.escape(pen.getCommands(),quote=True)}"/>')
                x+=font['hmtx'].metrics[key][0]
            if not any('d=""' not in path for path in paths): fail('Font glyphs contain no drawable outlines')
            result=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {-units} {max(x,units)} {units*1.5}"><title>{html.escape(text)}</title><g transform="scale(1 -1)">'+''.join(paths)+'</g></svg>'
            Path(dst).write_text(result,encoding='utf-8')
            return
        if any(key in font for key in ('fvar','CFF2','COLR','CBDT','sbix','SVG ')):
            fail('Outline conversion supports static monochrome fonts only; variable, color and bitmap fonts are rejected')
        error=float(options.get('max_error',1))
        if not 0 < error <= 100: fail('Maximum curve error must be greater than zero and at most 100 font units')
        glyph_order=font.getGlyphOrder()
        glyph_set=font.getGlyphSet()
        if output_format=='ttf':
            if 'CFF ' not in font: fail('Expected a static CFF OpenType input')
            from fontTools.pens.ttGlyphPen import TTGlyphPen
            from fontTools.pens.cu2quPen import Cu2QuPen
            from fontTools.ttLib import newTable
            glyphs={}
            for name in glyph_order:
                pen=TTGlyphPen(None)
                glyph_set[name].draw(Cu2QuPen(pen,max_err=float(options.get('max_error',1)),reverse_direction=True))
                glyphs[name]=pen.glyph()
            font['glyf']=newTable('glyf'); font['glyf'].glyphs=glyphs; font['glyf'].glyphOrder=glyph_order
            font['loca']=newTable('loca')
            del font['CFF ']
            if 'VORG' in font: del font['VORG']
            font.sfntVersion='\x00\x01\x00\x00'
            font['maxp']=newTable('maxp'); font['maxp'].tableVersion=0x00010000
            for key in ('maxPoints','maxContours','maxCompositePoints','maxCompositeContours','maxZones','maxTwilightPoints','maxStorage','maxFunctionDefs','maxInstructionDefs','maxStackElements','maxSizeOfInstructions','maxComponentElements','maxComponentDepth'):
                setattr(font['maxp'],key,2 if key=='maxZones' else 0)
            font['maxp'].numGlyphs=len(glyph_order)
            font['post'].formatType=2.0
            font['post'].extraNames=[]; font['post'].mapping={}
        else:
            if 'glyf' not in font: fail('Expected a TrueType outline input')
            from fontTools.fontBuilder import FontBuilder
            from fontTools.pens.t2CharStringPen import T2CharStringPen
            from fontTools.pens.qu2cuPen import Qu2CuPen
            strings={}
            for name in glyph_order:
                pen=T2CharStringPen(font['hmtx'].metrics[name][0],glyph_set)
                glyph_set[name].draw(Qu2CuPen(pen,max_err=float(options.get('max_error',1)),all_cubic=True))
                strings[name]=pen.getCharString()
            ps=font['name'].getDebugName(6) or 'ConvertedFont'
            ps=''.join(ch for ch in ps if ch.isalnum() or ch=='-') or 'ConvertedFont'
            font.sfntVersion='OTTO'
            builder=FontBuilder(font=font,isTTF=False)
            builder.isTTF=False
            builder.setupCFF(ps,{'FullName':font['name'].getDebugName(4) or ps,'FamilyName':font['name'].getDebugName(1) or ps,'Weight':'Regular'},strings,{})
            for key in ('glyf','loca','fpgm','prep','cvt ','gasp','hdmx','LTSH'):
                if key in font: del font[key]
            font.sfntVersion='OTTO'
            builder.setupMaxp()
            font['post'].formatType=3.0
        font.flavor=None
        font.save(dst)


def register_tools(register,by_id):
    for source,target in (('ttf','otf'),('otf','ttf')):
        register(f'{source}-to-{target}',f'{source.upper()} to {target.upper()}','Fonts',(source,),(target,),'Convert static monochrome font outlines with FontTools. Hinting is discarded and curves may be approximated; variable/color/bitmap fonts are rejected. Names, cmap and compatible tables are retained.',convert,packages=('fontTools',),options=('max_error',),max_size=25)
    for key,name in (('font-preview','Font preview'),('font-glyph-preview','Font glyph preview')):
        register(key,name,'Fonts',('ttf','otf','woff','woff2'),('svg',),'Render actual glyph outlines as a self-contained SVG; no system font substitution.',convert,packages=('fontTools',),options=('text',),max_size=25)
