"""Etape 2d : generation de l'atlas de facades (textures PBR procedurales).

Atlas 2048 x 2048 = 4 styles (colonnes) x 4 lignes :
    ligne 0 : etage, variante A      ligne 1 : etage, variante B
    ligne 2 : rez-de-chaussee        ligne 3 : mur nu (pignons, murs aveugles)
Styles : 0 vieille ville, 1 maison, 2 moderne, 3 annexe / garage
Une cellule = une travee de facade : 3 m de large x 3 m (etage) ou 3,6 m (rez).

Sorties (web/data/facades/) :
    albedo.png  RGB = couleur, A = masque du crepi (teinte par batiment)
    normal.png  carte de normales (relief des encadrements, retraits des fenetres)
    orm.png     R = occlusion, G = rugosite, B = metal
"""
import os
import numpy as np
from PIL import Image
from scipy import ndimage
import config as C

S = 512
OUT = os.path.join(C.WEB, 'data', 'facades')
os.makedirs(OUT, exist_ok=True)
rng = np.random.default_rng(7)


_CACHE = {}


def bruit(s, octaves=6, persist=0.55, base=4):
    """Bruit fractal 2D PERIODIQUE (raccord parfait d'une travee a l'autre).
    Meme parametres -> meme bruit pour toutes les cellules (pas de couture)."""
    key = (s, octaves, round(persist, 3), base)
    if key in _CACHE:
        return _CACHE[key]
    r = np.random.default_rng(hash(key) % 2**32)
    f = np.fft.fftfreq(s)
    fr = np.sqrt(f[:, None] ** 2 + f[None, :] ** 2)
    fr[0, 0] = 1.0
    beta = 1.0 + (1.0 - persist) * 2.2
    spec = np.fft.fft2(r.standard_normal((s, s))) / fr ** beta
    spec[fr < base / s * 0.5] = 0        # retire les tres basses frequences
    spec[fr > base * 2 ** octaves / s] = 0
    out = np.real(np.fft.ifft2(spec)).astype(np.float32)
    out = (out - out.min()) / (out.max() - out.min() + 1e-6)
    _CACHE[key] = out
    return out


class Cell:
    """Cellule de dessin en metres (origine en bas a gauche)."""

    def __init__(self, w=3.0, h=3.0):
        self.w, self.h = w, h
        g = bruit(S)
        f = bruit(S, octaves=3, base=24)
        crepi = 236 + (g - 0.5) * 18 + (f - 0.5) * 14
        self.rgb = np.stack([crepi, crepi * 0.995, crepi * 0.985], -1).astype(np.float32)
        self.mask = np.ones((S, S), np.float32)          # 1 = crepi teintable
        self.haut = 0.5 + (f - 0.5) * 0.04                 # relief (0 = fond de fenetre)
        self.rough = np.full((S, S), 0.92, np.float32)
        self.metal = np.zeros((S, S), np.float32)

    def px(self, x0, y0, x1, y1):
        X0 = int(round(x0 / self.w * S)); X1 = int(round(x1 / self.w * S))
        Y0 = int(round(S - y1 / self.h * S)); Y1 = int(round(S - y0 / self.h * S))
        return slice(max(Y0, 0), min(Y1, S)), slice(max(X0, 0), min(X1, S))

    def rect(self, x0, y0, x1, y1, rgb, haut=None, rough=None, metal=None, mask=0.0, bruit_amp=8):
        sl = self.px(x0, y0, x1, y1)
        sh = self.rgb[sl].shape[:2]
        if sh[0] == 0 or sh[1] == 0:
            return
        n = (rng.random(sh) - 0.5) * bruit_amp
        self.rgb[sl] = np.array(rgb, np.float32) + n[..., None]
        self.mask[sl] = mask
        if haut is not None:
            self.haut[sl] = haut
        if rough is not None:
            self.rough[sl] = rough
        if metal is not None:
            self.metal[sl] = metal

    def lignes_h(self, x0, y0, x1, y1, pas, rgb, ep=0.012, haut=None):
        y = y0 + pas
        while y < y1 - 1e-6:
            self.rect(x0, y - ep / 2, x1, y + ep / 2, rgb, haut=haut, bruit_amp=4)
            y += pas

    def lignes_v(self, x0, y0, x1, y1, pas, rgb, ep=0.012, haut=None):
        x = x0 + pas
        while x < x1 - 1e-6:
            self.rect(x - ep / 2, y0, x + ep / 2, y1, rgb, haut=haut, bruit_amp=4)
            x += pas

    def vitre(self, x0, y0, x1, y1, cadre=(245, 245, 240), ep=0.06, croisillon=True, imposte=True, teinte=(28, 36, 44)):
        """Fenetre en retrait : cadre + vitrage reflechissant."""
        self.rect(x0, y0, x1, y1, cadre, haut=0.18, rough=0.55, mask=0)
        gx0, gy0, gx1, gy1 = x0 + ep, y0 + ep, x1 - ep, y1 - ep
        self.rect(gx0, gy0, gx1, gy1, teinte, haut=0.08, rough=0.04, metal=0.25, mask=0, bruit_amp=3)
        # interieur : degrade + rideau clair sur un cote (casse la repetition)
        sl = self.px(gx0, gy0, gx1, gy1)
        hh, ww = self.rgb[sl].shape[:2]
        if hh and ww:
            grad = np.linspace(1.25, 0.75, hh)[:, None, None]
            self.rgb[sl] *= grad
            if rng.random() < 0.7:
                cw = int(ww * rng.uniform(0.15, 0.32))
                side = slice(0, cw) if rng.random() < 0.5 else slice(ww - cw, ww)
                plis = 0.75 + 0.25 * np.sin(np.linspace(0, cw / 5.0, cw))[None, :, None]
                col = np.array([rng.uniform(150, 200), rng.uniform(140, 185), rng.uniform(125, 165)])
                cur = self.rgb[sl][:, side]
                cur[:] = cur * 0.55 + (col * plis) * 0.45 * np.linspace(1.0, 0.8, hh)[:, None, None]
                self.rgb[sl][:, side] = cur
        if croisillon:
            xm = (x0 + x1) / 2
            self.rect(xm - ep / 2, y0, xm + ep / 2, y1, cadre, haut=0.18, rough=0.55)
        if imposte:
            yt = y0 + (y1 - y0) * 0.68
            self.rect(x0, yt - ep / 2, x1, yt + ep / 2, cadre, haut=0.18, rough=0.55)

    def coulures(self, x0, x1, y_haut, longueur=0.9, force=22):
        """Salissures verticales sous un appui de fenetre."""
        sl = self.px(x0, max(y_haut - longueur, 0), x1, y_haut)
        hh, ww = self.rgb[sl].shape[:2]
        if not hh or not ww:
            return
        v = np.linspace(1, 0, hh)[:, None] ** 1.5
        s = ndimage.zoom(rng.random((1, max(ww // 6, 2))), (1, ww / max(ww // 6, 2)), order=1)[:, :ww]
        d = force * v * (0.4 + s)
        self.rgb[sl] -= d[..., None]

    def salissure_bas(self, h=0.6, force=30):
        sl = self.px(0, 0, self.w, h)
        hh = self.rgb[sl].shape[0]
        if hh:
            v = np.linspace(0, 1, hh)[:, None] ** 2
            n = bruit(S, octaves=4, base=8)[sl]
            self.rgb[sl] -= (force * v * (0.6 + 0.6 * n))[..., None]

    def finaliser(self):
        rgb = np.clip(self.rgb, 0, 255)
        # occlusion : creux autour des fenetres
        ao = 1.0 - np.clip(ndimage.gaussian_filter(self.haut, 6) - self.haut, 0, 1) * 2.2
        ao = np.clip(ao, 0.35, 1.0)
        rgb = rgb * (0.55 + 0.45 * ao)[..., None]
        # normales (v vers le haut)
        h = ndimage.gaussian_filter(self.haut, 0.8)
        dx = np.gradient(h, axis=1) * S / self.w * 0.10
        dy = -np.gradient(h, axis=0) * S / self.h * 0.10
        n = np.stack([-dx, -dy, np.ones_like(h)], -1)
        n /= np.linalg.norm(n, axis=-1, keepdims=True)
        nrm = ((n * 0.5 + 0.5) * 255).astype(np.uint8)
        alb = np.clip(rgb, 0, 255).astype(np.uint8)
        # R = masque du crepi teintable (l'AO est deja integree a la couleur)
        orm = np.dstack([self.mask * 255, self.rough * 255, self.metal * 255]).astype(np.uint8)
        return alb, nrm, orm


PIERRE = (214, 196, 158)        # calcaire jaune du Jura
PIERRE_GRISE = (175, 172, 165)
VOLETS = [(58, 86, 64), (92, 66, 46), (120, 128, 118), (150, 60, 50)]


def vieille_ville(var):
    c = Cell(3.0, 3.0)
    x0, x1, y0, y1 = 0.95, 2.05, 0.85, 2.45
    c.rect(x0 - 0.15, y0 - 0.12, x1 + 0.15, y1 + 0.16, PIERRE, haut=0.62, rough=0.85)   # encadrement
    c.rect(x0 - 0.2, y0 - 0.14, x1 + 0.2, y0 - 0.02, (200, 186, 152), haut=0.75, rough=0.8)  # appui
    c.vitre(x0, y0, x1, y1)
    vol = VOLETS[0 if var == 0 else 1]
    if var == 0:      # volets ouverts
        for a, b in ((x0 - 0.72, x0 - 0.17), (x1 + 0.17, x1 + 0.72)):
            c.rect(a, y0, b, y1, vol, haut=0.68, rough=0.7)
            c.lignes_h(a + 0.04, y0 + 0.04, b - 0.04, y1 - 0.04, 0.055, [v * 0.7 for v in vol], haut=0.64)
    else:             # volets fermes
        c.rect(x0, y0, x1, y1, vol, haut=0.32, rough=0.7)
        c.rect((x0 + x1) / 2 - 0.01, y0, (x0 + x1) / 2 + 0.01, y1, [v * 0.5 for v in vol], haut=0.3)
        c.lignes_h(x0 + 0.04, y0 + 0.04, x1 - 0.04, y1 - 0.04, 0.055, [v * 0.7 for v in vol], haut=0.3)
    c.coulures(x0 - 0.1, x1 + 0.1, y0 - 0.14, 0.8)
    c.rect(0, 2.9, 3.0, 3.0, (225, 222, 215), haut=0.56, bruit_amp=6, mask=1)   # bandeau d'etage
    return c


def vieille_ville_rdc():
    c = Cell(3.0, 3.6)
    c.rect(0, 0, 3.0, 0.55, PIERRE_GRISE, haut=0.6, rough=0.9, bruit_amp=14)       # soubassement
    c.lignes_v(0, 0, 3.0, 0.55, 0.5, (130, 128, 122), ep=0.02, haut=0.55)
    x0, x1, y0, y1 = 0.55, 2.45, 0.0, 2.55
    c.rect(x0 - 0.2, y0, x1 + 0.2, y1 + 0.25, PIERRE, haut=0.64, rough=0.85)
    # arc
    sl = c.px(x0 - 0.2, y1 - 0.2, x1 + 0.2, y1 + 0.55)
    c.rect(x0 - 0.2, y1, x1 + 0.2, y1 + 0.45, PIERRE, haut=0.64)
    c.vitre(x0, 0.45, x1, y1, cadre=(70, 52, 38), ep=0.07, croisillon=True, imposte=True)
    c.rect(x0, 0.0, x1, 0.45, (70, 52, 38), haut=0.2, rough=0.6)                   # allege bois
    c.salissure_bas(0.7, 26)
    c.rect(0, 3.48, 3.0, 3.6, (228, 224, 216), haut=0.58, mask=1)
    return c


def maison(var):
    c = Cell(3.0, 3.0)
    x0, x1, y0, y1 = 0.9, 2.1, 0.9, 2.3
    c.rect(x0 - 0.04, y0 - 0.04, x1 + 0.04, y1 + 0.22, (235, 235, 232), haut=0.45, rough=0.7)
    c.rect(x0 - 0.06, y1 + 0.02, x1 + 0.06, y1 + 0.2, (190, 192, 194), haut=0.58, rough=0.5, metal=0.4)  # caisson de store
    c.rect(x0 - 0.08, y0 - 0.06, x1 + 0.08, y0 + 0.01, (160, 162, 165), haut=0.72, rough=0.4, metal=0.6)  # tablette alu
    c.vitre(x0, y0, x1, y1, cadre=(244, 244, 242), ep=0.07, croisillon=True, imposte=False)
    if var == 1:   # store a lamelles a moitie baisse
        yb = y0 + (y1 - y0) * 0.45
        c.rect(x0 + 0.02, yb, x1 - 0.02, y1, (196, 198, 196), haut=0.15, rough=0.5, metal=0.3)
        c.lignes_h(x0 + 0.02, yb, x1 - 0.02, y1, 0.08, (150, 152, 150), ep=0.015, haut=0.13)
    c.coulures(x0, x1, y0 - 0.06, 0.6, 14)
    return c


def maison_rdc():
    c = Cell(3.0, 3.6)
    c.rect(0, 0, 3.0, 0.38, (165, 165, 162), haut=0.56, rough=0.9, bruit_amp=12)
    x0, x1, y0, y1 = 0.9, 2.1, 1.0, 2.45
    c.rect(x0 - 0.04, y0 - 0.04, x1 + 0.04, y1 + 0.22, (235, 235, 232), haut=0.45, rough=0.7)
    c.rect(x0 - 0.06, y1 + 0.02, x1 + 0.06, y1 + 0.2, (190, 192, 194), haut=0.58, rough=0.5, metal=0.4)
    c.rect(x0 - 0.08, y0 - 0.06, x1 + 0.08, y0 + 0.01, (160, 162, 165), haut=0.72, rough=0.4, metal=0.6)
    c.vitre(x0, y0, x1, y1, cadre=(244, 244, 242), ep=0.07, imposte=False)
    c.coulures(x0, x1, y0 - 0.06, 0.5, 12)
    c.salissure_bas(0.5, 24)
    return c


def moderne(var):
    c = Cell(3.0, 3.0)
    c.rect(0, 0, 3.0, 0.95, (226, 224, 220), haut=0.55, rough=0.85, mask=1)
    y0, y1 = 0.95, 2.6
    alu = (62, 64, 68)
    c.vitre(0.0, y0, 3.0, y1, cadre=alu, ep=0.05, croisillon=True, imposte=False, teinte=(34, 44, 52))
    c.rect(0, y0, 0.05, y1, alu, haut=0.2, rough=0.4, metal=0.7)
    c.rect(2.95, y0, 3.0, y1, alu, haut=0.2, rough=0.4, metal=0.7)
    if var == 1:   # stores a lamelles exterieurs
        yb = y0 + (y1 - y0) * rng.uniform(0.3, 0.6)
        c.rect(0.05, yb, 2.95, y1, (175, 178, 180), haut=0.22, rough=0.5, metal=0.5)
        c.lignes_h(0.05, yb, 2.95, y1, 0.07, (120, 124, 126), ep=0.012, haut=0.2)
    c.rect(0, y1, 3.0, y1 + 0.12, (90, 92, 96), haut=0.62, rough=0.5, metal=0.6)   # caisson
    return c


def moderne_rdc():
    c = Cell(3.0, 3.6)
    alu = (58, 60, 64)
    c.vitre(0.0, 0.08, 3.0, 3.15, cadre=alu, ep=0.06, croisillon=True, imposte=True, teinte=(38, 46, 52))
    c.rect(0, 0, 3.0, 0.08, (120, 120, 118), haut=0.5, rough=0.9)
    c.rect(0, 3.15, 3.0, 3.6, (210, 208, 204), haut=0.6, rough=0.85, mask=1)
    return c


def annexe(var):
    c = Cell(3.0, 3.0)
    # bardage bois vertical (teintable)
    c.lignes_v(0, 0, 3.0, 3.0, 0.14, (120, 112, 100), ep=0.012, haut=0.42)
    if var == 0:
        c.rect(1.05, 1.6, 1.95, 2.3, (90, 90, 90), haut=0.4)
        c.vitre(1.1, 1.65, 1.9, 2.25, cadre=(80, 80, 80), ep=0.04, croisillon=False, imposte=False)
    return c


def annexe_rdc():
    c = Cell(3.0, 3.6)
    c.lignes_v(0, 0, 3.0, 3.6, 0.14, (120, 112, 100), ep=0.012, haut=0.42)
    c.rect(0.35, 0.0, 2.65, 2.25, (150, 150, 148), haut=0.25, rough=0.5, metal=0.5)   # porte de garage
    c.lignes_h(0.35, 0.0, 2.65, 2.25, 0.45, (95, 96, 98), ep=0.02, haut=0.2)
    c.salissure_bas(0.4, 20)
    return c


def nu(style):
    c = Cell(3.0, 3.0)
    if style == 3:
        c.lignes_v(0, 0, 3.0, 3.0, 0.14, (120, 112, 100), ep=0.012, haut=0.42)
    # taches d'humidite douces
    t = bruit(S, octaves=5, base=3)
    c.rgb -= (np.clip(t - 0.55, 0, 1) * 40)[..., None]
    return c


def main():
    styles = [
        [vieille_ville(0), vieille_ville(1), vieille_ville_rdc(), nu(0)],
        [maison(0), maison(1), maison_rdc(), nu(1)],
        [moderne(0), moderne(1), moderne_rdc(), nu(2)],
        [annexe(0), annexe(1), annexe_rdc(), nu(3)],
    ]
    A = np.zeros((4 * S, 4 * S, 3), np.uint8)
    N = np.zeros((4 * S, 4 * S, 3), np.uint8)
    O = np.zeros((4 * S, 4 * S, 3), np.uint8)
    for col, cells in enumerate(styles):
        for row, cell in enumerate(cells):
            a, n, o = cell.finaliser()
            # ligne 0 en haut de l'image ; le shader inverse v
            A[row * S:(row + 1) * S, col * S:(col + 1) * S] = a
            N[row * S:(row + 1) * S, col * S:(col + 1) * S] = n
            O[row * S:(row + 1) * S, col * S:(col + 1) * S] = o
    Image.fromarray(A, 'RGB').save(os.path.join(OUT, 'albedo.jpg'), quality=90)
    Image.fromarray(N, 'RGB').save(os.path.join(OUT, 'normal.png'), optimize=True)
    Image.fromarray(O, 'RGB').save(os.path.join(OUT, 'orm.png'), optimize=True)
    # apercu leger pour controle
    Image.fromarray(A).resize((1024, 1024)).save(os.path.join(C.TRAVAIL, 'apercu_facades.jpg'), quality=85)
    print('Atlas de facades ecrit dans', OUT)


if __name__ == '__main__':
    main()
