"""Software shading of a spherical surface with moving refractive bands."""
from functools import lru_cache
import math
import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QImage, QPainter, QColor, QPen, QRadialGradient
from gui.style import with_alpha
from gui.theme import C


@lru_cache(maxsize=5)
def geometry(n):
    v=np.linspace(-1,1,n,dtype=np.float32)
    y,x=np.meshgrid(v,v,indexing='ij')
    d=x*x+y*y
    z=np.sqrt(np.clip(1-d,0,1))
    edge=np.clip((1-d)*n*.45,0,1)
    return x,y,z,edge


def surface(n,t,energy,accent,plasma):
    x,y,z,edge=geometry(n)
    # Rotate the view in object space. z is the depth at the front intersection.
    a=.47*math.sin(t*.45)-.61
    u=x*math.cos(a)+y*math.sin(a)
    v=y*math.cos(a)-x*math.sin(a)
    b=.5*t
    q=u*math.cos(b)-z*math.sin(b)
    r=z*math.cos(b)+u*math.sin(b)
    bend=.28*np.sin(q*3.7+r*1.6+t*.67)+(.12+energy*.14)*np.sin(r*5-v*3-t)
    field=v+bend+.22*q*r
    if plasma:
        field+=.18*np.sin(4*v+3*q+t*.61)
    # The gradient perturbs the normal sampled by the moving strip lights.
    ny,nx=np.gradient(field)
    nx=x+nx*z*n*.125
    ny=y+ny*z*n*.125
    inv=1/np.sqrt(nx*nx+ny*ny+z*z+.001)
    shine=np.clip((-.48*nx-.67*ny+.55*z)*inv,0,1)
    rim=(1-z)**2
    stripes=(.5+.5*np.cos(field*(13 if plasma else 24)-t*1.2))**3
    fiber=(.5+.5*np.cos(field*128-t*3))**5
    band=np.exp(-((field+.14)*3.1)**2)
    glow=np.exp(-((field-.47)*5)**2)
    cold=.11+.32*shine+.5*band+.32*stripes*z+.16*fiber+energy*.17
    light=.12*shine**3+.96*shine**20+.44*stripes*band+.7*rim+.1*fiber
    gold=glow*(.35+.6*stripes+.3*energy)
    tint=QColor(accent).getRgb()
    from gui.look import LOOK
    shine_tint={"ice":(140,224,255),"violet":(182,96,255),"mint":(78,245,162),
                "mono":tint}.get(LOOK.get("reflection"),(255,149,58))
    data=np.empty((n,n,4),dtype=np.uint8)
    for k in range(3):
        value=(7,9,17)[k]+cold*tint[k]*(.32+.54*band)+(12,28,95)[k]*z+255*light+shine_tint[k]*gold
        data[:,:,k]=np.clip(value,0,255)
    data[:,:,3]=edge*255
    return QImage(data.data,n,n,QImage.Format.Format_RGBA8888).copy()


def paint(p,x,y,r,t,energy,accent,plasma=True,mini=False):
    if r<2:return
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setPen(Qt.PenStyle.NoPen)
    r*=1+.017*math.sin(1.7*t)+.06*energy
    from gui.look import LOOK
    halo=QRadialGradient(x,y,r*1.55)
    for stop,strength in ((0,.22),(.58,.13),(.77,.035),(1,0)):
        halo.setColorAt(stop,with_alpha(accent,strength*LOOK.glow))
    p.setBrush(halo)
    p.drawEllipse(QPointF(x,y),r*1.55,r*1.55)
    n=64 if mini else min(320,max(128,round(r/20)*32))
    raster=surface(n,t,energy,accent,plasma)
    p.drawImage(QRectF(x-r,y-r,r*2,r*2),raster)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(with_alpha(C.WHITE,.35),1))
    p.drawEllipse(QPointF(x,y),r-.5,r-.5)
    p.restore()
