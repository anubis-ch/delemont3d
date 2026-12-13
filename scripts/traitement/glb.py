"""Ecriture minimale de fichiers glTF binaires (.glb) - sans dependance."""
import json, struct
import numpy as np


class GLB:
    def __init__(self):
        self.bin = bytearray()
        self.j = {'asset': {'version': '2.0', 'generator': 'Delemont3D'},
                  'scene': 0, 'scenes': [{'nodes': []}], 'nodes': [], 'meshes': [],
                  'buffers': [], 'bufferViews': [], 'accessors': [],
                  'materials': [], 'textures': [], 'images': [], 'samplers': []}

    def _view(self, data: bytes, target=None):
        while len(self.bin) % 4:
            self.bin.append(0)
        off = len(self.bin)
        self.bin.extend(data)
        bv = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data)}
        if target:
            bv['target'] = target
        self.j['bufferViews'].append(bv)
        return len(self.j['bufferViews']) - 1

    def accessor(self, arr, target=34962, minmax=False):
        arr = np.ascontiguousarray(arr)
        if arr.dtype == np.float64:
            arr = arr.astype(np.float32)
        comp = {np.dtype('float32'): 5126, np.dtype('uint32'): 5125,
                np.dtype('uint16'): 5123, np.dtype('uint8'): 5121}[arr.dtype]
        ncomp = 1 if arr.ndim == 1 else arr.shape[1]
        typ = {1: 'SCALAR', 2: 'VEC2', 3: 'VEC3', 4: 'VEC4'}[ncomp]
        bv = self._view(arr.tobytes(), target)
        acc = {'bufferView': bv, 'componentType': comp, 'count': int(arr.shape[0]), 'type': typ}
        if minmax:
            a2 = arr.reshape(arr.shape[0], -1)
            acc['min'] = a2.min(axis=0).tolist()
            acc['max'] = a2.max(axis=0).tolist()
        if arr.dtype == np.uint8 and ncomp > 1:
            acc['normalized'] = True
        self.j['accessors'].append(acc)
        return len(self.j['accessors']) - 1

    def image(self, jpg_bytes, mime='image/jpeg'):
        bv = self._view(jpg_bytes)
        self.j['images'].append({'bufferView': bv, 'mimeType': mime})
        if not self.j['samplers']:
            self.j['samplers'].append({'magFilter': 9729, 'minFilter': 9987, 'wrapS': 33071, 'wrapT': 33071})
        self.j['textures'].append({'source': len(self.j['images']) - 1, 'sampler': 0})
        return len(self.j['textures']) - 1

    def material(self, name, tex=None, rough=0.9, color=(1, 1, 1, 1), double=False):
        m = {'name': name, 'pbrMetallicRoughness': {'baseColorFactor': list(color),
             'metallicFactor': 0.0, 'roughnessFactor': rough}}
        if tex is not None:
            m['pbrMetallicRoughness']['baseColorTexture'] = {'index': tex}
        if double:
            m['doubleSided'] = True
        self.j['materials'].append(m)
        return len(self.j['materials']) - 1

    def mesh(self, name, material, pos, idx, normal=None, uv=None, extra=None):
        """extra : dict nom_attribut_glTF (ex. '_FACUV') -> tableau numpy."""
        attrs = {'POSITION': self.accessor(pos.astype(np.float32), minmax=True)}
        if normal is not None:
            attrs['NORMAL'] = self.accessor(normal.astype(np.float32))
        if uv is not None:
            attrs['TEXCOORD_0'] = self.accessor(uv.astype(np.float32))
        for k, v in (extra or {}).items():
            attrs[k] = self.accessor(v)
        idx = idx.astype(np.uint32 if pos.shape[0] > 65535 else np.uint16).ravel()
        prim = {'attributes': attrs, 'indices': self.accessor(idx, target=34963), 'material': material}
        self.j['meshes'].append({'name': name, 'primitives': [prim]})
        self.j['nodes'].append({'name': name, 'mesh': len(self.j['meshes']) - 1})
        self.j['scenes'][0]['nodes'].append(len(self.j['nodes']) - 1)

    def save(self, path):
        for k in ('textures', 'images', 'samplers'):
            if not self.j[k]:
                del self.j[k]
        while len(self.bin) % 4:
            self.bin.append(0)
        self.j['buffers'] = [{'byteLength': len(self.bin)}]
        js = json.dumps(self.j, separators=(',', ':')).encode('utf-8')
        while len(js) % 4:
            js += b' '
        total = 12 + 8 + len(js) + 8 + len(self.bin)
        with open(path, 'wb') as f:
            f.write(struct.pack('<III', 0x46546C67, 2, total))
            f.write(struct.pack('<I4s', len(js), b'JSON'))
            f.write(js)
            f.write(struct.pack('<I4s', len(self.bin), b'BIN\x00'))
            f.write(bytes(self.bin))
