import numpy as np
from affine import Affine

class AffineTransform:
    def __init__(self):
        self.matrix = None
    def fit(self, pixels, gps_points):
        src = np.array([
            [pixels[0][0], pixels[0][1], 1],
            [pixels[1][0], pixels[1][1], 1],
            [pixels[2][0], pixels[2][1], 1],
        ])
        dst = np.array([
            
            [gps_points[0][1], gps_points[0][0]],
            [gps_points[1][1], gps_points[1][0]],
            [gps_points[2][1], gps_points[2][0]],
        ])
        M = np.linalg.solve(src, dst)
        self.matrix = Affine(M[0,0], M[1,0], M[2,0], M[0,1], M[1,1], M[2,1]) 

    def pixel_to_gps(self, px, py):
        lon, lat = self.matrix * (px, py)
        return lat, lon
    
    def gps_to_pixel(self, lat, lon):
        px, py = ~self.matrix * (lon, lat)
        return px, py
