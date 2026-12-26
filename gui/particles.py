"""A continuous 3D particle surface for voice, tool events and briefings."""
import math
import time
from functools import lru_cache

import cv2
import numpy as np
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage, QPainter, QColor

TAU = math.tau


@lru_cache(maxsize=10)
def palette(ink):
    color = QColor(ink)
    h, s, v, _ = color.getHsv()
    shadow = QColor.fromHsv((max(0,h)+(18 if h>90 else -12))%360, min(s+90,255), 185)
    colors = [(0,0,0),tuple(c*.34 for c in shadow.getRgb()[:3]),
              shadow.getRgb()[:3], color.getRgb()[:3], (240,250,255),(255,255,255)]
    rgb = np.array([np.interp(np.arange(256),[0,16,56,112,202,255],channel)
                    for channel in zip(*colors)],dtype=np.uint8).T
    return np.ascontiguousarray(rgb[:,::-1])


class Sculpture:
    """Stable particle IDs let any two shapes interpolate without a hard cut."""

    def __init__(self):
        rng = np.random.default_rng(42)
        self.u,self.v = np.meshgrid(np.arange(384,dtype='f')/384,np.arange(128,dtype='f')/128)
        self.u,self.v = self.u.ravel(),self.v.ravel()
        self.a = self.u*TAU
        self.b = self.v*TAU
        self.ra,self.rb,self.rc = rng.random((3,self.u.size),dtype='f')
        self.dust = (self.rc**18)*.14
        self.target = None
        self.last = self.source = None
        self.started = 0

    def shape(self, key, values, t, energy):
        a,b,u,v = self.a,self.b,self.u,self.v
        sin,cos = np.sin,np.cos
        if key == 'sphere':
            # A rippling shell. Broad folds move independently of the fine ripples.
            lat = (v-.5)*math.pi
            fold = sin(3*a+2.6*sin(b+t*.44)-t*.64)
            wave = sin(5*a+3*b+t*.84+fold*1.7)
            lat = lat+(.24*fold+.105*wave+.046*sin(8*b-t)) * cos(lat)
            rad = .87+.075*wave+.045*sin(a*2-b*3+t)+self.dust
            rad += energy*(.07+.075*sin(b*5+t*4+a*2))
            x = rad*cos(lat)*cos(a)
            y = rad*sin(lat)
            z = rad*cos(lat)*sin(a)
            light = (.15+.85*abs(cos(a+.8))**3)*(.26+.74*cos(b*3+t*.51+fold)**2)
            light += .4*(self.ra**8)
        elif key == 'globe':
            lat = (v-.5)*math.pi
            lines = (np.arange(u.size)%16==0) | (np.arange(u.size)//384%8==0)
            x,y,z = cos(lat)*sin(a),sin(lat),cos(lat)*cos(a)
            light = .12+.86*lines+.48*(sin(4*a+sin(7*b))+cos(3*b+sin(6*a))>.92)
        elif key == 'mail':
            x = (u-.5)*1.95
            y = (v-.5)*1.26
            z = .06*sin(b+t)
            edge = np.minimum(.975-abs(x),.63-abs(y))<.021
            seams = (abs(y-.15+.78*abs(x))<.018) | ((abs(y+.12-.77*abs(x))<.017)&(abs(x)>.18))
            light = .105+.87*(edge|seams)
            z += seams*.08
        elif key == 'files':
            x = (u-.5)*1.8
            y = (np.floor(v*4)-1.5)*(.31+.044*sin(t))
            z = ((v*4)%1-.5)*1.27
            light = .11+.9*((abs(x)>.87)|(abs(z)>.588))
        elif key in ('chart','tasks','system'):
            vals = np.array(values or (1,), dtype='f')
            n = len(vals)
            heights = 1.53 * vals/(100 if key=='system' else max(.001,vals.max()))
            section = np.floor(u*n).astype('i')
            theta = (u*n-section)*TAU
            x = (section.astype('f')+.5)*2/n-1 + .68/n*cos(theta)
            z = .68/n*sin(theta)
            y = .74-v*heights[section]
            light = .32+.54*(v>.965)+.48*abs(sin(theta))
            light = np.where(heights[section]>0, light,.003)
        elif key == 'path':
            nodes = np.array(values,dtype='f').reshape(-1,3)
            nodes -= nodes.mean(axis=0)
            nodes /= max(.001,np.linalg.norm(nodes,axis=1).max())
            pos = np.minimum(self.ra*(len(nodes)-1),len(nodes)-1.00001)
            i = pos.astype('i')
            xyz = nodes[i]+(nodes[i+1]-nodes[i])*(pos-i)[:,None]
            x,y,z = xyz.T
            x,y,z = x+.019*cos(b),-y+.019*sin(b),z+self.dust
            light = .08+.64*cos(self.ra*3-t*1.6)**12
        elif key == 'clock':
            x,y,z = cos(a),sin(a),.04*cos(b)
            hand = v<.55
            theta = np.where(v<.29,t*.45,-2.)
            x = np.where(hand,cos(theta)*u*.78,x*(.92+.08*self.rb))
            y = np.where(hand,sin(theta)*u*.78,y*(.92+.08*self.rb))
            light = .16+.45*(cos(a*12)>.95)
        elif key == 'atom':
            angle = np.floor(v*3)*TAU/3
            x = cos(a)*cos(angle)-.3*sin(a)*sin(angle)
            y = cos(a)*sin(angle)+.3*sin(a)*cos(angle)
            z = .86*sin(a)
            light = .14+1.6*cos(a+t*1.8+angle)**30
            x,y = x+self.dust,y+self.dust
        else:  # travelling sound or weather front
            x = (u-.5)*2.22
            y = (.35+.16*sin(a*2+t))*sin(2*a+t*1.7+b*.56)+.6*(v-.5)
            z = .5*cos(b)
            light = .19+.55*cos(b*3)**4
        tilt = .42 if key in ('sphere','files','globe') else -.13
        y,z = y*math.cos(tilt)-z*math.sin(tilt),y*math.sin(tilt)+z*math.cos(tilt)
        return x,y,z,light

    def draw(self,p,cx,cy,r,t,energy,ink,key='sphere',values=(),yaw=0,motion=True):
        if r < 8:
            return
        now = time.monotonic()
        target = (key,values if key in ("chart","path") else ())
        if self.target != target:
            self.started,self.target,self.source = now,target,self.last
        x,y,z,light = self.shape(key,values,t,energy)
        spin = yaw + (t*.26 if key in ('sphere','globe','atom') else .32*math.sin(t*.66))
        points = (x*math.cos(spin)-z*math.sin(spin),y,z*math.cos(spin)+x*math.sin(spin),light)
        if self.source is not None and motion and now-self.started < 1.18:
            k = np.clip((now-self.started)*1.2-.35*self.rb,0,1)
            k = k*k*(3-2*k)
            points = tuple(old+(new-old)*k for old,new in zip(self.source,points))
        else:
            self.source = None
        self.last = points
        x,y,z,light = points

        side = max(120,min(640,round(r*2.7)))
        scale = (side/2.7)/(1-z*.155)
        ix = (x*scale+side/2).astype('i')
        iy = (y*scale+side/2).astype('i')
        idx = iy.clip(0,side-1)*side+ix.clip(0,side-1)
        light = light*(.74+.46*z)*(.38+.88*self.ra)
        density = np.bincount(idx,weights=light,minlength=side*side).reshape(side,side).astype('f')
        bloom = cv2.resize(density,(side//5,side//5),interpolation=cv2.INTER_AREA)
        bloom = cv2.GaussianBlur(bloom,(11,11),2.3)
        field = density*.79 + cv2.GaussianBlur(density,(5,5),.83)*.6
        from gui.look import LOOK
        field += cv2.resize(bloom,(side,side))*.73*LOOK.glow
        exposure = 60 if key in ("tasks","system","chart","mail","files") else 113
        intensity = cv2.convertScaleAbs(field,alpha=exposure*(side/460)**1.17*(1+energy*.34))
        pixels = cv2.applyColorMap(intensity,palette(QColor(ink).name()).reshape(256,1,3))
        image = QImage(pixels.data,side,side,side*3,QImage.Format.Format_BGR888)
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(cx-1.35*r,cy-1.35*r,2.7*r,2.7*r),image)
        p.restore()
