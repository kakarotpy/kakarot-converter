import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw


def fail(message):
    from .extended import ExtendedError
    raise ExtendedError(message)


def image(files,dst,output_format,options,names,identifier):
    from .engines import image_convert
    from .extended import inspect_metadata
    if identifier=='texture-inspect':
        with Image.open(files[0]) as source:
            source.verify()
        data=inspect_metadata(files[0],Path(names[0]).suffix.lstrip('.'))
        data['layer_preservation']=False
        Path(dst).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    else: image_convert(files[0],dst,output_format,options)


def audio(files,dst,output_format,options,names,identifier):
    from .engines import ffmpeg_convert
    ffmpeg_convert(files[0],dst,options)


def thumbnail(files,dst,output_format,options,names,identifier):
    import numpy as np
    from .extended import _safe_model_load
    scene=_safe_model_load(files[0],Path(names[0]).suffix.lstrip('.'))
    mesh=scene.to_mesh()
    if len(mesh.faces)>100000: fail('Preview is limited to 100000 triangles; simplify the model first')
    vertices=mesh.vertices.copy()
    if not np.isfinite(vertices).all(): fail('Mesh vertices must be finite')
    vertices-=mesh.bounds.mean(axis=0)
    angle=math.radians(35)
    rotation=np.array([[math.cos(angle),0,-math.sin(angle)],[math.sin(angle)*.5,math.sqrt(.75),math.cos(angle)*.5],[math.sin(angle)*math.sqrt(.75),-.5,math.cos(angle)*math.sqrt(.75)]])
    projected=vertices@rotation.T
    span=max(float(np.ptp(projected[:,:2],axis=0).max()),1e-9)
    size=max(128,min(1024,int(options.get('size',512))))
    xy=projected[:,:2]*(size*.8/span)+size/2
    xy[:,1]=size-xy[:,1]
    canvas=Image.new('RGB',(size,size),'#f3f1eb')
    draw=ImageDraw.Draw(canvas)
    depth=projected[mesh.faces,2].mean(axis=1)
    for index in np.argsort(depth):
        face=mesh.faces[index]
        points=[tuple(point) for point in xy[face]]
        normal=mesh.face_normals[index]
        light=abs(float(normal@np.array([.3,.5,.8])))
        shade=int(70+100*min(1,light))
        draw.polygon(points,fill=(shade,shade+15,shade),outline='#16231d')
    canvas.save(dst,'PNG')


def dae(files,dst,output_format,options,names,identifier):
    from defusedxml import ElementTree
    root=ElementTree.parse(files[0]).getroot()
    for node in root.iter():
        if node.tag.rsplit('}',1)[-1]=='init_from': fail('DAE external resources are not loaded; upload a geometry-only model')
    from .extended import _model_convert
    _model_convert(files,dst,output_format,options,names,identifier)


def register_tools(register,by_id):
    Image.init()
    for source,target in (('tga','png'),('dds','png'),('png','tga'),('png','dds'),('bmp','png')):
        source_codec=Image.registered_extensions().get('.'+source)
        target_codec=Image.registered_extensions().get('.'+target)
        if source_codec in Image.OPEN and target_codec in Image.SAVE:
            register(f'{source}-to-{target}',f'{source.upper()} to {target.upper()}','Game assets',(source,),(target,),'Convert the decoded texture image with Pillow; layers, mipmaps and engine-specific texture features are not retained.',image,packages=('PIL',),max_size=50)
    register('texture-inspect','Texture metadata inspector','Game assets',('png','dds','tga','bmp','jpg','webp'),('json',),'Inspect real texture dimensions, decoded image mode, frame count and format.',image,packages=('PIL',),max_size=50,mode='inspect')
    for source,target in (('wav','ogg'),('ogg','wav'),('flac','wav'),('wav','flac')):
        register(f'{source}-to-{target}',f'{source.upper()} to {target.upper()}','Game assets',(source,),(target,),'Transcode an audio asset through FFmpeg. OGG/Vorbis encoding is lossy; decoding cannot restore discarded audio information.',audio,executables=('ffmpeg',),max_size=100)
    for key,name in (('model-preview','3D model preview'),('model-thumbnail','3D model thumbnail generator')):
        register(key,name,'3D models',('obj','stl','ply','off','glb','gltf'),('png',),'Generate an orthographic mesh preview in PNG. Materials, textures, lighting and animation are not reproduced; at most 100000 triangles.',thumbnail,packages=('trimesh','numpy','PIL'),options=('size',),max_size=100)
    register('dae-to-glb','DAE to GLB','3D models',('dae',),('glb',),'Convert compatible geometry-only COLLADA scenes through trimesh/pycollada. External resource references are rejected.',dae,packages=('trimesh','collada','defusedxml'),max_size=50)
