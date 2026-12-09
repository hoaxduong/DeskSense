"""Convert a NVIDIA SimReady asset (OpenUSD + UsdPreviewSurface) into a glTF binary (.glb).

    python usd2glb.py <root.usd> <out.glb> [--tex-size 512] [--max-tris 40000]

What carries over: triangulated meshes (instance proxies included) baked to world space,
Z-up -> Y-up, normals, the `st` UVs, GeomSubset material splits, and UsdPreviewSurface
materials (diffuse colour/texture, ORM texture -> glTF occlusion + metallicRoughness,
normal map, opacity, UsdTransform2d tiling baked into the UVs). MDL graphs, physics and
semantic metadata are ignored. For the web, identical corners are welded, meshes above
--max-tris are decimated (quadric, borders kept so UV seams survive; UVs and normals are
taken from the nearest original vertex), and textures are downscaled to --tex-size and
re-encoded as JPEG (PNG when they carry alpha).

Needs: usd-core numpy scipy pillow pygltflib pyfqmr
"""

from __future__ import annotations

import argparse
import io
import os
from dataclasses import dataclass, field

import numpy as np
import pyfqmr
from scipy.spatial import cKDTree
from PIL import Image as PILImage
from pxr import Gf, Usd, UsdGeom, UsdShade
from pygltflib import (
    GLTF2,
    Accessor,
    Asset,
    Attributes,
    Buffer,
    BufferView,
    Image,
    Material,
    Mesh,
    Node,
    NormalMaterialTexture,
    OcclusionTextureInfo,
    PbrMetallicRoughness,
    Primitive,
    Sampler,
    Scene,
    Texture,
    TextureInfo,
)

FLOAT, UINT32 = 5126, 5125
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963


@dataclass
class Mat:
    name: str
    base_color: tuple[float, float, float, float] = (0.8, 0.8, 0.8, 1.0)
    base_tex: str | None = None
    orm_tex: str | None = None  # R = occlusion, G = roughness, B = metallic (glTF layout)
    rough_tex: str | None = None  # roughness-only texture (channel noted below)
    normal_tex: str | None = None
    roughness: float = 0.5
    metallic: float = 0.0
    uv_scale: tuple[float, float] = (1.0, 1.0)
    uv_offset: tuple[float, float] = (0.0, 0.0)
    blend: bool = False


@dataclass
class Builder:
    gltf: GLTF2 = field(default_factory=GLTF2)
    blob: bytearray = field(default_factory=bytearray)
    images: dict[str, int] = field(default_factory=dict)
    materials: dict[str, int] = field(default_factory=dict)
    tex_size: int = 512

    def view(self, data: bytes, target: int | None) -> int:
        while len(self.blob) % 4:
            self.blob.append(0)
        self.gltf.bufferViews.append(
            BufferView(buffer=0, byteOffset=len(self.blob), byteLength=len(data), target=target)
        )
        self.blob.extend(data)
        return len(self.gltf.bufferViews) - 1

    def accessor(self, arr: np.ndarray, kind: str, target: int | None) -> int:
        comp = UINT32 if arr.dtype == np.uint32 else FLOAT
        acc = Accessor(
            bufferView=self.view(arr.tobytes(), target),
            componentType=comp,
            count=len(arr),
            type=kind,
        )
        if kind == "VEC3" and comp == FLOAT:
            acc.min = arr.min(axis=0).tolist()
            acc.max = arr.max(axis=0).tolist()
        self.gltf.accessors.append(acc)
        return len(self.gltf.accessors) - 1

    def texture(self, path: str) -> int:
        if path not in self.images:
            img = PILImage.open(path)
            img.thumbnail((self.tex_size, self.tex_size), PILImage.Resampling.LANCZOS)
            out = io.BytesIO()
            if img.mode in ("RGBA", "LA") and img.getchannel("A").getextrema()[0] < 255:
                img.save(out, "PNG", optimize=True)
                mime = "image/png"
            else:
                img.convert("RGB").save(out, "JPEG", quality=85, optimize=True)
                mime = "image/jpeg"
            data = out.getvalue()
            self.gltf.images.append(
                Image(bufferView=self.view(data, None), mimeType=mime, name=os.path.basename(path))
            )
            self.gltf.textures.append(Texture(source=len(self.gltf.images) - 1, sampler=0))
            self.images[path] = len(self.gltf.textures) - 1
        return self.images[path]

    def material(self, m: Mat) -> int:
        if m.name in self.materials:
            return self.materials[m.name]
        pbr = PbrMetallicRoughness(
            baseColorFactor=list(m.base_color),
            roughnessFactor=1.0 if (m.orm_tex or m.rough_tex) else m.roughness,
            metallicFactor=1.0 if m.orm_tex else m.metallic,
        )
        if m.base_tex:
            pbr.baseColorTexture = TextureInfo(index=self.texture(m.base_tex))
        mr = m.orm_tex or m.rough_tex
        if mr:
            pbr.metallicRoughnessTexture = TextureInfo(index=self.texture(mr))
        mat = Material(name=m.name, pbrMetallicRoughness=pbr, doubleSided=False)
        if m.orm_tex:
            mat.occlusionTexture = OcclusionTextureInfo(index=self.texture(m.orm_tex))
        if m.normal_tex:
            mat.normalTexture = NormalMaterialTexture(index=self.texture(m.normal_tex))
        if m.blend:
            mat.alphaMode = "BLEND"
        self.gltf.materials.append(mat)
        self.materials[m.name] = len(self.gltf.materials) - 1
        return self.materials[m.name]


def _source(inp: UsdShade.Input) -> tuple[UsdShade.Shader, str] | None:
    if not inp or not inp.HasConnectedSource():
        return None
    src, out_name, _ = inp.GetConnectedSource()
    return UsdShade.Shader(src.GetPrim()), out_name


def _file(shader: UsdShade.Shader) -> str | None:
    f = shader.GetInput("file")
    val = f.Get() if f else None
    return val.resolvedPath or None if val else None


def read_material(material: UsdShade.Material) -> Mat:
    m = Mat(name=material.GetPrim().GetName())
    surface = None
    for prim in Usd.PrimRange(material.GetPrim()):
        sh = UsdShade.Shader(prim)
        if sh and sh.GetIdAttr().Get() == "UsdPreviewSurface":
            surface = sh
            break
    if surface is None:
        return m

    def tex_of(name: str) -> tuple[str | None, str | None, UsdShade.Shader | None]:
        src = _source(surface.GetInput(name))
        if not src:
            return None, None, None
        sh, out = src
        if sh.GetIdAttr().Get() != "UsdUVTexture":
            return None, None, None
        return _file(sh), out, sh

    def value(name: str, default):
        inp = surface.GetInput(name)
        v = inp.Get() if inp and not inp.HasConnectedSource() else None
        return default if v is None else v

    base, _, base_sh = tex_of("diffuseColor")
    c = value("diffuseColor", Gf.Vec3f(0.8, 0.8, 0.8))
    opacity = float(value("opacity", 1.0))
    m.base_tex = base
    m.base_color = (1.0, 1.0, 1.0, opacity) if base else (c[0], c[1], c[2], opacity)
    m.blend = opacity < 0.999

    rough, rough_ch, rough_sh = tex_of("roughness")
    metal, metal_ch, _ = tex_of("metallic")
    if rough and rough == metal and rough_ch == "g" and metal_ch == "b":
        m.orm_tex = rough
    elif rough and rough_ch == "g":
        m.rough_tex = rough
    m.roughness = float(value("roughness", 0.5))
    m.metallic = float(value("metallic", 0.0))

    normal, _, normal_sh = tex_of("normal")
    m.normal_tex = normal

    # Tiling: UsdTransform2d between the primvar reader and the textures (shared by all).
    for sh in (base_sh, rough_sh, normal_sh):
        if not sh:
            continue
        st = _source(sh.GetInput("st"))
        if st and st[0].GetIdAttr().Get() == "UsdTransform2d":
            s = st[0].GetInput("scale")
            t = st[0].GetInput("translation")
            if s and s.Get() is not None:
                m.uv_scale = (float(s.Get()[0]), float(s.Get()[1]))
            if t and t.Get() is not None:
                m.uv_offset = (float(t.Get()[0]), float(t.Get()[1]))
            break
    return m


def corner_values(primvar: UsdGeom.Primvar, counts, indices, n_points: int) -> np.ndarray | None:
    """Expand a primvar to one value per face corner."""
    if not primvar or not primvar.HasValue():
        return None
    vals = np.asarray(primvar.ComputeFlattened(), dtype=np.float32)
    interp = primvar.GetInterpolation()
    n_corners = int(np.sum(counts))
    if interp == UsdGeom.Tokens.faceVarying and len(vals) == n_corners:
        return vals
    if interp in (UsdGeom.Tokens.vertex, UsdGeom.Tokens.varying) and len(vals) == n_points:
        return vals[indices]
    if interp == UsdGeom.Tokens.uniform:
        return np.repeat(vals, counts, axis=0)
    if interp == UsdGeom.Tokens.constant:
        return np.repeat(vals[:1], n_corners, axis=0)
    return None


def fan(counts: np.ndarray) -> np.ndarray:
    """Corner indices of a fan triangulation, plus the face each triangle came from."""
    tris, faces = [], []
    start = 0
    for f, n in enumerate(counts):
        for k in range(1, n - 1):
            tris.append((start, start + k, start + k + 1))
            faces.append(f)
        start += n
    return np.asarray(tris, dtype=np.int64), np.asarray(faces, dtype=np.int64)


def decimate(
    verts: np.ndarray, faces: np.ndarray, ratio: float, keep_borders: bool = True
) -> tuple[np.ndarray, np.ndarray]:
    """Quadric decimation of one primitive. `verts` = [pos(3) | normal(3)? | uv(2)?] rows."""
    target = max(int(len(faces) * ratio), 12)
    if target >= len(faces):
        return verts, faces
    simplifier = pyfqmr.Simplify()
    simplifier.setMesh(verts[:, :3].astype(np.float64), faces.astype(np.int32))
    simplifier.simplify_mesh(
        target_count=target, aggressiveness=7, preserve_border=keep_borders, verbose=False
    )
    pos, new_faces, _ = simplifier.getMesh()
    # Carry the other attributes over from the nearest original vertex.
    _, nearest = cKDTree(verts[:, :3]).query(pos)
    out = verts[nearest].copy()
    out[:, :3] = pos
    if out.shape[1] >= 6:
        n = out[:, 3:6]
        out[:, 3:6] = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    return out, np.asarray(new_faces, dtype=np.int64)


# Row vectors: [x, y, z] @ M = [x, z, -y]
Z_UP_TO_Y_UP = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], dtype=np.float64)


def count_tris(stage: Usd.Stage) -> int:
    total = 0
    for prim in stage.Traverse(Usd.TraverseInstanceProxies()):
        if prim.IsA(UsdGeom.Mesh):
            counts = np.asarray(UsdGeom.Mesh(prim).GetFaceVertexCountsAttr().Get() or [])
            total += int(np.sum(np.maximum(counts - 2, 0)))
    return total


def convert(
    src: str, dst: str, tex_size: int = 512, max_tris: int = 40_000, keep_borders: bool = True
) -> None:
    stage = Usd.Stage.Open(src, Usd.Stage.LoadAll)
    ratio = min(1.0, max_tris / max(count_tris(stage), 1))
    z_up = UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z
    scale = UsdGeom.GetStageMetersPerUnit(stage)
    b = Builder(tex_size=tex_size)
    stats = {"verts": 0, "tris": 0}
    b.gltf.asset = Asset(generator="DeskSense usd2glb", version="2.0")
    b.gltf.samplers.append(Sampler(wrapS=10497, wrapT=10497))
    cache = UsdGeom.XformCache()

    for prim in stage.Traverse(Usd.TraverseInstanceProxies()):
        if not prim.IsA(UsdGeom.Mesh) or not UsdGeom.Imageable(prim).ComputeVisibility() == "inherited":
            continue
        if UsdGeom.Imageable(prim).ComputePurpose() in ("guide", "proxy"):
            continue
        mesh = UsdGeom.Mesh(prim)
        points = np.asarray(mesh.GetPointsAttr().Get() or [], dtype=np.float64)
        counts = np.asarray(mesh.GetFaceVertexCountsAttr().Get() or [], dtype=np.int64)
        indices = np.asarray(mesh.GetFaceVertexIndicesAttr().Get() or [], dtype=np.int64)
        if len(points) == 0 or len(counts) == 0:
            continue

        xf = np.asarray(cache.GetLocalToWorldTransform(prim), dtype=np.float64)  # row-vector
        lin, trans = xf[:3, :3], xf[3, :3]
        pos = points @ lin + trans
        normal_m = np.linalg.inv(lin).T
        if z_up:
            pos = pos @ Z_UP_TO_Y_UP
        pos *= scale

        pv = UsdGeom.PrimvarsAPI(prim)
        nrm = corner_values(pv.GetPrimvar("normals"), counts, indices, len(points))
        if nrm is None and mesh.GetNormalsAttr().HasValue():
            raw = np.asarray(mesh.GetNormalsAttr().Get(), dtype=np.float32)
            interp = mesh.GetNormalsInterpolation()
            n_corners = int(counts.sum())
            if interp == UsdGeom.Tokens.faceVarying and len(raw) == n_corners:
                nrm = raw
            elif len(raw) == len(points):
                nrm = raw[indices]
        if nrm is not None:
            nrm = nrm.astype(np.float64) @ normal_m
            if z_up:
                nrm = nrm @ Z_UP_TO_Y_UP
            nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
        uv = corner_values(pv.GetPrimvar("st"), counts, indices, len(points))

        corner_pos = pos[indices]
        tris, tri_face = fan(counts)
        if np.linalg.det(lin) < 0:
            tris = tris[:, [0, 2, 1]]

        # Material per face: GeomSubsets if present, else the mesh binding.
        binding = UsdShade.MaterialBindingAPI(prim)
        face_mat = np.full(len(counts), -1, dtype=np.int64)
        mats: list[Mat] = []
        for subset in binding.GetMaterialBindSubsets():
            bound = UsdShade.MaterialBindingAPI(subset.GetPrim()).ComputeBoundMaterial()[0]
            if not bound:
                continue
            mats.append(read_material(bound))
            face_mat[np.asarray(subset.GetIndicesAttr().Get(), dtype=np.int64)] = len(mats) - 1
        default = binding.ComputeBoundMaterial()[0]
        if np.any(face_mat < 0):
            mats.append(read_material(default) if default else Mat(name="default"))
            face_mat[face_mat < 0] = len(mats) - 1

        primitives = []
        tri_mat = face_mat[tri_face]
        for mi, m in enumerate(mats):
            sel = tris[tri_mat == mi]
            if len(sel) == 0:
                continue
            corners = sel.reshape(-1)
            cols = [corner_pos[corners]]
            if nrm is not None:
                cols.append(nrm[corners])
            if uv is not None:
                t = uv[corners].astype(np.float64)
                t = t * np.asarray(m.uv_scale) + np.asarray(m.uv_offset)
                t[:, 1] = 1.0 - t[:, 1]  # USD origin is bottom-left, glTF top-left
                cols.append(t)
            # Weld identical corners back into shared vertices.
            stacked = np.hstack(cols)
            _, first, idx = np.unique(
                np.round(stacked, 5), axis=0, return_index=True, return_inverse=True
            )
            verts = stacked[first]
            faces = idx.reshape(-1, 3)
            if ratio < 1.0:
                verts, faces = decimate(verts, faces, ratio, keep_borders)
            attrs = Attributes(
                POSITION=b.accessor(verts[:, 0:3].astype(np.float32), "VEC3", ARRAY_BUFFER)
            )
            col = 3
            if nrm is not None:
                attrs.NORMAL = b.accessor(
                    verts[:, col : col + 3].astype(np.float32), "VEC3", ARRAY_BUFFER
                )
                col += 3
            if uv is not None:
                attrs.TEXCOORD_0 = b.accessor(
                    verts[:, col : col + 2].astype(np.float32), "VEC2", ARRAY_BUFFER
                )
            stats["verts"] += len(verts)
            stats["tris"] += len(faces)
            idx = faces.reshape(-1).astype(np.uint32)
            primitives.append(
                Primitive(
                    attributes=attrs,
                    indices=b.accessor(idx, "SCALAR", ELEMENT_ARRAY_BUFFER),
                    material=b.material(m),
                )
            )
        if primitives:
            b.gltf.meshes.append(Mesh(name=prim.GetName(), primitives=primitives))
            b.gltf.nodes.append(Node(name=prim.GetName(), mesh=len(b.gltf.meshes) - 1))

    b.gltf.scenes.append(Scene(nodes=list(range(len(b.gltf.nodes)))))
    b.gltf.scene = 0
    b.gltf.buffers.append(Buffer(byteLength=len(b.blob)))
    b.gltf.set_binary_blob(bytes(b.blob))
    b.gltf.save_binary(dst)
    print(
        f"{os.path.basename(dst)}: {len(b.gltf.nodes)} meshes, {len(b.gltf.materials)} materials, "
        f"{stats['verts']} verts, {stats['tris']} tris, {os.path.getsize(dst) / 1e6:.2f} MB"
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--tex-size", type=int, default=512)
    ap.add_argument("--max-tris", type=int, default=40_000)
    ap.add_argument(
        "--loose-borders",
        action="store_true",
        help="let decimation move open borders too (much smaller, may smear UV seams)",
    )
    args = ap.parse_args()
    convert(args.src, args.dst, args.tex_size, args.max_tris, not args.loose_borders)
