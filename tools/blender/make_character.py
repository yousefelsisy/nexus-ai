"""Generate the NEXUS AI stylized employee character (GLB) with Blender headless.

Run:
  ~/workspace/tools/blender/blender -b --factory-startup -noaudio \
    --python tools/blender/make_character.py -- \
    [output.glb] [--preview DIR]

Defaults: output = frontend/public/models/employee.glb (repo-relative),
plus employee.blend beside this script as editable source.

Design (2026-12-22 polish): adult proportions (~1.79 m incl. hair, head
~0.27 m, visible neck, sloped shoulders) instead of the earlier toy-like
big-head figure. The torso/hips/limbs/neck are lofted tapered forms (no
stacked-sphere seams or puffy arms), the head is a shaped sphere with a
tapered jaw and flattened face plane, and the hair is a solidified shell
following the skull with a swept fringe and strand ridges, leaving the
forehead open. Face: small almond eyes with lids, thin brows, bridged
nose, subtle mouth, no blush discs. Hands have separated tapered fingers.
Rigid-skinned parts joined into one mesh on a simple bone rig. Materials
are named Shirt/Pants/Skin/Hair/Shoes/Eyes so the frontend can tint
Shirt/Skin/Hair/Pants per employee; detail pieces reuse those same
materials so tinting never breaks them. Clips: idle / typing / wave (all
seated, matching the office desks; typing hands reach forward at desk
height) and walk (standing, in place). Budget: < 25k triangles and
< 700 KB so many clones stay cheap on modest GPUs.
"""
import bmesh
import bpy
import math
import os
import sys
import traceback
from mathutils import Vector

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def material(name, rgba, roughness=0.65):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    return m


def _finish(obj, name, mat, bone):
    obj.name = name
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    vg = obj.vertex_groups.new(name=bone)
    vg.add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
    obj.select_set(False)
    return obj


def ellipsoid(name, loc, scale, mat, bone, segments=14, rings=10,
              rot=(0, 0, 0), deform=None):
    """Ellipsoid, optionally vertex-shaped in unit-sphere space first.

    deform(Vector) -> Vector receives the unit-sphere position (front is
    -Y, up is +Z) and returns the shaped position before scaling.
    """
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=segments, ring_count=rings, radius=1.0, location=loc
    )
    obj = bpy.context.active_object
    if deform is not None:
        for v in obj.data.vertices:
            v.co = deform(Vector(v.co))
    obj.scale = scale
    obj.rotation_euler = tuple(math.radians(a) for a in rot)
    return _finish(obj, name, mat, bone)


def detail(name, loc, scale, mat, bone, rot=(0, 0, 0), deform=None):
    """Small ellipsoid (face/clothing detail, fingers)."""
    return ellipsoid(name, loc, scale, mat, bone, segments=10, rings=8,
                     rot=rot, deform=deform)


def loft(name, rings, mat, bone, segments=18):
    """Smooth tapered form through horizontal elliptical rings.

    rings: list of (cx, cy, cz, rx, ry) bottom -> top. Used for torso,
    hips, neck and limbs so silhouettes taper like cloth/body instead of
    bulging like stacked spheres. Ends are fan-capped (hidden inside
    neighbouring parts).
    """
    verts = []
    for cx, cy, cz, rx, ry in rings:
        for i in range(segments):
            a = 2.0 * math.pi * i / segments
            verts.append((cx + rx * math.cos(a), cy + ry * math.sin(a), cz))
    faces = []
    for r in range(len(rings) - 1):
        for i in range(segments):
            j = (i + 1) % segments
            faces.append((r * segments + i, r * segments + j,
                          (r + 1) * segments + j, (r + 1) * segments + i))
    bottom = len(verts)
    verts.append((rings[0][0], rings[0][1], rings[0][2] - 0.012))
    top = len(verts)
    verts.append((rings[-1][0], rings[-1][1], rings[-1][2] + 0.012))
    last = (len(rings) - 1) * segments
    for i in range(segments):
        j = (i + 1) % segments
        faces.append((bottom, j, i))
        faces.append((top, last + i, last + j))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return _finish(obj, name, mat, bone)


def tube(name, start, end, r_start, r_end, mat, bone, vertices=10):
    """Tapered tube between two points (nose bridge, thumb, laces)."""
    start, end = Vector(start), Vector(end)
    direction = end - start
    bpy.ops.mesh.primitive_cone_add(
        vertices=vertices, radius1=r_start, radius2=r_end,
        depth=direction.length, location=(start + end) / 2,
    )
    obj = bpy.context.active_object
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(
        direction.normalized())
    return _finish(obj, name, mat, bone)


def torus(name, loc, major, minor, mat, bone, scale=(1, 1, 1), rot=(0, 0, 0),
          major_segments=22, minor_segments=7):
    bpy.ops.mesh.primitive_torus_add(
        major_segments=major_segments, minor_segments=minor_segments,
        major_radius=major, minor_radius=minor, location=loc,
    )
    obj = bpy.context.active_object
    obj.scale = scale
    obj.rotation_euler = tuple(math.radians(a) for a in rot)
    return _finish(obj, name, mat, bone)


def curve_tube(name, points, radius, mat, bone):
    """Bevelled Bezier tube through points, converted to mesh (mouth, lids,
    hair strand ridges)."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 2
    cu.resolution_u = 5
    spline = cu.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    for bp, co in zip(spline.bezier_points, points):
        bp.co = co
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    obj = bpy.data.objects.new(name, cu)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.convert(target="MESH")
    obj = bpy.context.active_object
    return _finish(obj, name, mat, bone)


# ---------------------------------------------------------------- shaping

def shape_head(p):
    """Unit sphere -> head: tapered jaw/chin, flatter face plane, slight
    cheekbones and brow ridge. Front is -Y."""
    x, y, z = p.x, p.y, p.z
    if z < 0:  # jaw narrows toward the chin, chin sits a touch forward
        t = -z
        x *= 1.0 - 0.16 * t ** 1.6
        y *= 1.0 - 0.16 * t ** 1.5
        if y < 0:
            y -= 0.05 * t ** 2
    # Cheekbones: gentle widening just below eye level.
    x *= 1.0 + 0.025 * math.exp(-((z + 0.12) / 0.22) ** 2)
    # Temples slightly narrower than the cranium.
    x *= 1.0 - 0.05 * math.exp(-((z - 0.38) / 0.20) ** 2)
    if y < -0.25:  # flatten the face plane so features sit on it
        y = -0.25 + (y + 0.25) * 0.82
    if y < 0:  # brow ridge
        y -= 0.035 * math.exp(-((z - 0.20) / 0.13) ** 2) * (-y)
    return Vector((x, y, z))


def shape_hair(p):
    """Unit sphere -> hair mass: a little extra volume swept back/up,
    flattened where it meets the forehead."""
    x, y, z = p.x, p.y, p.z
    if z > 0:
        z *= 1.04
        y += 0.06 * z  # sweep back over the crown
    if y < -0.4 and z < 0.45:  # hairline hugs the forehead
        y *= 0.94
    return Vector((x, y, z))


def taper_tip(p):
    """Ellipsoid -> finger/toe: narrows toward the -Z tip."""
    if p.z < 0:
        s = 1.0 + 0.38 * p.z
        return Vector((p.x * s, p.y * s, p.z))
    return p


def hair_shell(mat, bone):
    """Skull-following hair shell: shaped sphere clipped at an angled
    hairline (high at the forehead, lower at the nape), solidified so
    the edge has thickness instead of reading as a cap blob."""
    center = Vector((0, 0.014, 1.662))
    radii = Vector((0.111, 0.115, 0.126))
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=28, ring_count=20, radius=1.0, location=center)
    obj = bpy.context.active_object
    for v in obj.data.vertices:
        v.co = shape_hair(Vector(v.co))

    def hairline(p):
        # World-z threshold below which hair is cut away.
        if p.y > 0:      # back: down to the nape
            thr = 1.662 - 0.078 * p.y
        else:            # front: forehead open, hairline sweeps diagonally
            thr = 1.658 - 0.042 * p.y + 0.018 * p.x * (-p.y)
        if abs(p.x) > 0.82:  # slight sideburn dip
            thr -= 0.018
        return thr

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    doomed = []
    for v in bm.verts:
        world_z = center.z + v.co.z * radii.z
        if world_z < hairline(v.co):
            doomed.append(v)
        elif world_z < hairline(v.co) + 0.035:
            v.co.x *= 0.965  # edge tucks in toward the skull
            v.co.y *= 0.965
    bmesh.ops.delete(bm, geom=doomed, context="VERTS")
    bm.to_mesh(obj.data)
    bm.free()
    obj.scale = radii
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    mod = obj.modifiers.new("Solidify", "SOLIDIFY")
    mod.thickness = 0.011
    mod.offset = -1.0
    bpy.ops.object.modifier_apply(modifier=mod.name)
    obj.select_set(False)
    return _finish(obj, "Hair", mat, bone)


def build_character():
    mats = {
        # Shirt is the per-employee tint target in the frontend; keep it a
        # mid-tone blue so tinting by replacement reads well.
        "Shirt": material("Shirt", (0.02, 0.10, 0.65, 1)),
        "Pants": material("Pants", (0.05, 0.06, 0.12, 1)),
        "Skin": material("Skin", (0.80, 0.48, 0.32, 1), 0.55),
        "Hair": material("Hair", (0.05, 0.03, 0.02, 1), 0.45),
        "Shoes": material("Shoes", (0.75, 0.75, 0.78, 1), 0.45),
        "Eyes": material("Eyes", (0.03, 0.03, 0.05, 1), 0.25),
    }
    S, P, SK, H, SH, E = (mats[k] for k in
                          ("Shirt", "Pants", "Skin", "Hair", "Shoes", "Eyes"))
    parts = []

    # ---- Torso: one lofted shirt, waist taper -> chest -> sloped
    # shoulders; hips loft below, belt, visible tapered neck ----
    parts.append(loft("Shirt", [
        (0, 0, 0.995, 0.148, 0.096),
        (0, 0, 1.060, 0.150, 0.098),
        (0, 0, 1.140, 0.155, 0.101),
        (0, -0.002, 1.240, 0.170, 0.110),
        (0, -0.002, 1.330, 0.180, 0.113),
        (0, 0, 1.400, 0.183, 0.108),
        (0, 0, 1.445, 0.142, 0.094),
        (0, 0, 1.468, 0.082, 0.072),
    ], S, "spine", segments=20))
    parts.append(loft("Hips", [
        (0, 0, 0.892, 0.120, 0.088),
        (0, 0, 0.915, 0.158, 0.104),
        (0, 0, 0.980, 0.156, 0.102),
        (0, 0, 1.028, 0.148, 0.097),
    ], P, "hips", segments=20))
    parts.append(torus("Belt", (0, 0, 1.012), 0.132, 0.015, P, "hips",
                       scale=(1.13, 0.76, 0.55)))
    parts.append(detail("BeltBuckle", (0, -0.103, 1.012), (0.020, 0.007, 0.013),
                        SH, "hips"))
    # Neck: long enough to read between collar (~1.46) and jaw (~1.52).
    parts.append(loft("Neck", [
        (0, 0.002, 1.395, 0.050, 0.052),
        (0, 0, 1.460, 0.046, 0.049),
        (0, -0.002, 1.530, 0.044, 0.047),
        (0, -0.004, 1.575, 0.045, 0.047),
    ], SK, "spine", segments=14))
    # Trapezius slope into the shoulders.
    for side, sx in (("L", 1), ("R", -1)):
        parts.append(detail(f"Trapezius.{side}", (sx * 0.098, 0.010, 1.430),
                            (0.078, 0.052, 0.030), S, "spine",
                            rot=(0, 0, sx * -16)))

    # ---- Shirt details: open collar, placket, small buttons, pocket ----
    parts.append(torus("CollarBand", (0, 0.004, 1.462), 0.056, 0.013, S,
                       "spine", scale=(1.0, 0.92, 0.62)))
    parts.append(detail("Placket", (0, -0.101, 1.225), (0.014, 0.006, 0.155),
                        S, "spine", rot=(-3, 0, 0),
                        deform=lambda p: Vector((p.x, p.y, p.z if p.z > 0 else p.z * 0.82))))
    for i, (bz, by) in enumerate([(1.355, -0.114), (1.270, -0.115),
                                  (1.185, -0.110), (1.100, -0.106)]):
        parts.append(detail(f"Button{i + 1}", (0, by, bz),
                            (0.0075, 0.006, 0.0075), SH, "spine"))
    parts.append(detail("Pocket", (0.088, -0.094, 1.266),
                        (0.034, 0.006, 0.036), S, "spine", rot=(0, -14, 0),
                        deform=lambda p: Vector((p.x, p.y, p.z if p.z > 0 else p.z * 0.55))))
    parts.append(detail("PocketFlap", (0.089, -0.096, 1.302),
                        (0.035, 0.007, 0.008), P, "spine", rot=(0, -14, 0)))

    # ---- Head + face (front is -Y; head centre z=1.635, ~0.27 m tall) ----
    parts.append(ellipsoid("Head", (0, 0, 1.630), (0.105, 0.108, 0.133),
                           SK, "head", segments=24, rings=18,
                           deform=shape_head))
    # Hair shell (clean short cut) + sideburns.
    parts.append(hair_shell(H, "head"))
    for side, sx in (("L", 1), ("R", -1)):
        parts.append(detail(f"Sideburn.{side}", (sx * 0.102, -0.014, 1.650),
                            (0.011, 0.016, 0.028), H, "head",
                            deform=taper_tip))
        # Almond eye: small white, dark iris, upper-lid line, tiny glint.
        parts.append(detail(f"EyeWhite.{side}", (sx * 0.038, -0.092, 1.646),
                            (0.0165, 0.008, 0.0105), SH, "head"))
        parts.append(detail(f"Eye.{side}", (sx * 0.038, -0.098, 1.646),
                            (0.0092, 0.005, 0.0092), E, "head"))
        parts.append(detail(f"Glint.{side}", (sx * 0.035, -0.102, 1.650),
                            (0.0026, 0.002, 0.0026), SH, "head"))
        parts.append(curve_tube(f"Eyelid.{side}", [
            (sx * 0.021, -0.094, 1.652), (sx * 0.038, -0.098, 1.657),
            (sx * 0.055, -0.093, 1.651),
        ], 0.0019, E, "head"))
        parts.append(detail(f"Brow.{side}", (sx * 0.040, -0.093, 1.683),
                            (0.023, 0.005, 0.0042), H, "head",
                            rot=(0, 0, sx * 5)))
        parts.append(detail(f"Ear.{side}", (sx * 0.102, 0.002, 1.632),
                            (0.013, 0.022, 0.032), SK, "head"))
    # Nose: bridge tube into a small tip/base.
    parts.append(tube("NoseBridge", (0, -0.090, 1.652), (0, -0.101, 1.614),
                      0.0065, 0.0085, SK, "head"))
    parts.append(detail("NoseTip", (0, -0.100, 1.602), (0.015, 0.010, 0.009),
                        SK, "head"))
    # Subtle closed smile + lower lip hint.
    parts.append(curve_tube("Mouth", [
        (-0.026, -0.086, 1.563), (-0.013, -0.090, 1.557),
        (0.0, -0.091, 1.556),
        (0.013, -0.090, 1.557), (0.026, -0.086, 1.563),
    ], 0.0032, E, "head"))
    parts.append(detail("LowerLip", (0, -0.087, 1.547), (0.014, 0.007, 0.006),
                        SK, "head"))

    # ---- Arms: tapered shirt sleeve to the elbow, rolled cuff, tapered
    # skin forearm, flat palm with separated tapered fingers ----
    for side, sx in (("L", 1), ("R", -1)):
        parts.append(detail(f"ShoulderCap.{side}", (sx * 0.170, 0, 1.400),
                            (0.062, 0.058, 0.060), S, f"upper_arm.{side}"))
        parts.append(loft(f"UpperArm.{side}", [
            (sx * 0.226, -0.004, 1.105, 0.043, 0.044),
            (sx * 0.218, -0.002, 1.210, 0.048, 0.049),
            (sx * 0.205, 0, 1.320, 0.053, 0.054),
            (sx * 0.196, 0, 1.408, 0.054, 0.055),
        ], S, f"upper_arm.{side}", segments=16))
        # Rolled cuff: shirt tube + thin dark edge at the elbow.
        parts.append(loft(f"SleeveCuff.{side}", [
            (sx * 0.228, -0.004, 1.082, 0.047, 0.048),
            (sx * 0.227, -0.004, 1.128, 0.049, 0.050),
        ], S, f"upper_arm.{side}", segments=16))
        parts.append(torus(f"CuffEdge.{side}", (sx * 0.228, -0.004, 1.086),
                           0.043, 0.006, P, f"upper_arm.{side}",
                           scale=(1.0, 1.0, 0.7)))
        parts.append(loft(f"Forearm.{side}", [
            (sx * 0.236, -0.005, 0.858, 0.029, 0.027),
            (sx * 0.234, -0.005, 0.940, 0.034, 0.032),
            (sx * 0.230, -0.004, 1.020, 0.041, 0.039),
            (sx * 0.227, -0.004, 1.095, 0.043, 0.041),
        ], SK, f"forearm.{side}", segments=16))
        # Palm thin front-to-back: palm-down typing, palm-forward waving.
        parts.append(detail(f"Hand.{side}", (sx * 0.237, -0.005, 0.788),
                            (0.044, 0.016, 0.064), SK, f"forearm.{side}",
                            deform=taper_tip))
        for i, (dx, flen) in enumerate([(-0.030, 0.044), (-0.010, 0.055),
                                        (0.010, 0.058), (0.029, 0.048)]):
            parts.append(detail(
                f"Finger.{side}{i + 1}",
                (sx * 0.237 + dx, -0.006, 0.730 - flen / 2),
                (0.0095, 0.010, flen / 2 + 0.012), SK, f"forearm.{side}",
                rot=(0, 0, -dx * 130), deform=taper_tip))
        parts.append(tube(f"Thumb.{side}", (sx * 0.205, -0.010, 0.800),
                          (sx * 0.188, -0.026, 0.742), 0.011, 0.008,
                          SK, f"forearm.{side}"))

    # ---- Legs: tapered trousers, cuff, sock, shaped shoe with laces ----
    for side, sx in (("L", 1), ("R", -1)):
        parts.append(loft(f"Thigh.{side}", [
            (sx * 0.092, -0.004, 0.495, 0.057, 0.060),
            (sx * 0.090, -0.002, 0.660, 0.070, 0.075),
            (sx * 0.088, 0, 0.820, 0.080, 0.086),
            (sx * 0.087, 0, 0.925, 0.082, 0.088),
        ], P, f"thigh.{side}", segments=16))
        parts.append(detail(f"Knee.{side}", (sx * 0.092, -0.012, 0.500),
                            (0.054, 0.056, 0.058), P, f"shin.{side}"))
        parts.append(loft(f"Shin.{side}", [
            (sx * 0.095, 0.004, 0.115, 0.038, 0.040),
            (sx * 0.094, 0.006, 0.260, 0.047, 0.052),
            (sx * 0.093, 0.002, 0.400, 0.052, 0.056),
            (sx * 0.092, -0.002, 0.505, 0.055, 0.058),
        ], P, f"shin.{side}", segments=16))
        parts.append(loft(f"PantsCuff.{side}", [
            (sx * 0.095, 0.004, 0.108, 0.043, 0.045),
            (sx * 0.095, 0.004, 0.150, 0.044, 0.046),
        ], P, f"shin.{side}", segments=16))
        parts.append(detail(f"Sock.{side}", (sx * 0.095, 0.002, 0.088),
                            (0.034, 0.036, 0.032), SH, f"shin.{side}"))

        def shape_shoe(p, _sx=sx):
            # Toe (-Y) narrows and drops; heel stays fuller.
            if p.y < 0:
                t = -p.y
                p.x *= 1.0 - 0.03 * t ** 1.5
                if p.z > 0:
                    p.z *= 1.0 - 0.30 * t ** 1.5
            return p

        parts.append(detail(f"Shoe.{side}", (sx * 0.095, -0.038, 0.052),
                            (0.054, 0.110, 0.044), SH, f"shin.{side}",
                            deform=shape_shoe))
        parts.append(detail(f"ShoeSole.{side}", (sx * 0.095, -0.040, 0.016),
                            (0.056, 0.118, 0.015), P, f"shin.{side}",
                            deform=shape_shoe))
        for i, (ly, lz) in enumerate([(-0.028, 0.092), (-0.052, 0.084),
                                      (-0.076, 0.074)]):
            parts.append(tube(f"Lace.{side}{i + 1}",
                              (sx * 0.095 - 0.026, ly, lz),
                              (sx * 0.095 + 0.026, ly, lz),
                              0.0045, 0.0045, P, f"shin.{side}", vertices=8))
    return parts


def join_parts(parts):
    """Join into ONE skinned mesh (material groups keep Shirt/Skin/...
    tintable): 1 mesh / ~6 draw calls per clone, which matters when a
    whole office of clones renders on a modest GPU. Vertex groups (one
    per bone, rigid weights) merge by name on join."""
    bpy.ops.object.select_all(action="DESELECT")
    for obj in parts:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    joined = bpy.context.active_object
    joined.name = "Employee"
    return [joined]


def build_rig(parts):
    bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
    arm = bpy.context.active_object
    arm.name = "Rig"
    eb = arm.data.edit_bones
    hips = eb[0]
    hips.name = "hips"
    hips.head = (0, 0, 0.92)
    hips.tail = (0, 0, 1.08)

    def bone(name, head, tail, parent):
        b = eb.new(name)
        b.head = head
        b.tail = tail
        b.parent = parent
        return b

    spine = bone("spine", (0, 0, 1.08), (0, 0, 1.42), hips)
    bone("head", (0, 0, 1.46), (0, 0, 1.70), spine)
    for side, sx in (("L", 1), ("R", -1)):
        ua = bone(f"upper_arm.{side}", (sx * 0.195, 0, 1.41),
                  (sx * 0.226, 0, 1.11), spine)
        bone(f"forearm.{side}", (sx * 0.226, 0, 1.11), (sx * 0.236, 0, 0.86), ua)
        th = bone(f"thigh.{side}", (sx * 0.088, 0, 0.90),
                  (sx * 0.092, 0, 0.50), hips)
        bone(f"shin.{side}", (sx * 0.092, 0, 0.50), (sx * 0.095, 0, 0.10), th)
    bpy.ops.object.mode_set(mode="OBJECT")
    for obj in parts:
        mod = obj.modifiers.new("Armature", "ARMATURE")
        mod.object = arm
        obj.parent = arm
    return arm


# Pose conventions (verified by probe, character faces -Y):
#   up bones (hips/spine/head): +X leans forward, +Z tilts to character right
#   down bones (arms/legs):     -X swings forward, arm raise = -Z (L) / +Z (R)
#   hips location local Y is world +Z (lowering to sit = negative Y)
BONES = ["hips", "spine", "head",
         "upper_arm.L", "forearm.L", "upper_arm.R", "forearm.R",
         "thigh.L", "shin.L", "thigh.R", "shin.R"]

SEATED = {
    "hips": (0, 0, 0), "spine": (5, 0, 0), "head": (-3, 0, 0),
    "upper_arm.L": (-14, 0, -4), "forearm.L": (-40, 0, 3),
    "upper_arm.R": (-14, 0, 4), "forearm.R": (-40, 0, -3),
    "thigh.L": (-88, 0, -3), "shin.L": (86, 0, 0),
    "thigh.R": (-88, 0, 3), "shin.R": (86, 0, 0),
}
SEATED_HIPS_Y = -0.34  # hips centre ~0.58 m: on the 0.48 m office chair seat


def pose(overrides=None):
    p = dict(SEATED)
    if overrides:
        p.update(overrides)
    return p


def key_action(arm, name, keys):
    """keys: list of (frame, pose_dict, hips_loc_y). First == last for loops."""
    scene = bpy.context.scene
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    arm.animation_data.action = act
    for frame, p, hips_y in keys:
        scene.frame_set(frame)
        for bone_name in BONES:
            pb = arm.pose.bones[bone_name]
            pb.rotation_mode = "XYZ"
            pb.rotation_euler = tuple(math.radians(a) for a in p[bone_name])
            pb.keyframe_insert(data_path="rotation_euler", frame=frame)
        hips = arm.pose.bones["hips"]
        hips.location = (0, hips_y, 0)
        hips.keyframe_insert(data_path="location", frame=frame)
    return act


def build_animations(arm):
    arm.animation_data_create()

    # Idle (3 s loop): slow breathing, head glances with holds, forearms
    # settle — small amplitudes so it reads calm, not bobbing.
    idle = [
        (1, pose(), SEATED_HIPS_Y),
        (22, pose({"spine": (6.5, 0, 0), "head": (-4, -13, 2),
                   "forearm.L": (-37, 0, 3), "forearm.R": (-37, 0, -3)}),
         SEATED_HIPS_Y),
        (38, pose({"spine": (5.5, 0, 0), "head": (-4, -13, 2)}),
         SEATED_HIPS_Y),
        (58, pose({"spine": (6.5, 0, 0), "head": (-4, 12, -2),
                   "forearm.L": (-37, 0, 3), "forearm.R": (-37, 0, -3)}),
         SEATED_HIPS_Y),
        (74, pose({"spine": (5.5, 0, 0), "head": (-4, 12, -2)}),
         SEATED_HIPS_Y),
        (91, pose(), SEATED_HIPS_Y),
    ]
    key_action(arm, "idle", idle)

    def typing_pose(phase, nod=0.0):
        # phase +1: left hand taps down / right lifts, -1: opposite,
        # 0: both settle. Spine lean + upper -32 / forearm -58 puts
        # forearms near-horizontal, palms down, fingers forward just
        # above the 0.72-0.76 m desk top, elbows tucked.
        return pose({
            "spine": (10, 0, 0), "head": (1 + nod, 2 * phase, 0),
            "upper_arm.L": (-32 + 1.5 * phase, 0, -3),
            "forearm.L": (-56 - 4.5 * phase, 0, 5),
            "upper_arm.R": (-32 - 1.5 * phase, 0, 3),
            "forearm.R": (-56 + 4.5 * phase, 0, -5),
        })

    # Irregular tap rhythm (not a metronome), occasional both-hands beat.
    typing = [(f, typing_pose(ph, nod), SEATED_HIPS_Y) for f, ph, nod in [
        (1, 1, 0), (4, -1, 0), (7, 1, 1), (10, 0, 0), (14, -1, 0),
        (17, 1, 0), (21, -0.5, 1), (24, 0.5, 0), (28, -1, 0), (31, 1, 0),
        (34, 0, 0), (37, 1, 0),
    ]]
    key_action(arm, "typing", typing)

    def wave_pose(forearm_z, head_tilt=5):
        return pose({
            "spine": (3, 0, -2), "head": (-4, 0, head_tilt),
            "upper_arm.R": (-10, 0, 148),
            "forearm.R": (-6, 0, forearm_z),
        })

    # Anticipation dip, elbow-bent wave with easing amplitude, settle back.
    wave = [
        (1, pose(), SEATED_HIPS_Y),
        (8, pose({"upper_arm.R": (-20, 0, 60), "forearm.R": (-30, 0, -10),
                  "head": (-4, 0, 3)}), SEATED_HIPS_Y),
        (16, wave_pose(-16), SEATED_HIPS_Y),
        (23, wave_pose(13), SEATED_HIPS_Y),
        (30, wave_pose(-15), SEATED_HIPS_Y),
        (37, wave_pose(11), SEATED_HIPS_Y),
        (44, wave_pose(-7, 3), SEATED_HIPS_Y),
        (54, pose(), SEATED_HIPS_Y),
        (61, pose(), SEATED_HIPS_Y),
    ]
    key_action(arm, "wave", wave)

    def walk_pose(phase, passing=0):
        # phase +1: left leg forward; passing=1 at mid-stance (legs pass,
        # swing knee bends most, body highest). Counter-swinging arms,
        # hip roll/yaw, slight forward lean.
        swing_knee = 42 if passing else 14
        return {
            "hips": (2, 5 * phase, 3 * phase),
            "spine": (6, -5 * phase, -2 * phase), "head": (-4, 2 * phase, 0),
            "upper_arm.L": (20 * phase, 0, -5),
            "forearm.L": (-18 - 8 * max(phase, 0), 0, 2),
            "upper_arm.R": (-20 * phase, 0, 5),
            "forearm.R": (-18 - 8 * max(-phase, 0), 0, -2),
            "thigh.L": (-31 * phase, 0, -2),
            "shin.L": (10 + (swing_knee if phase < 0 or passing else 6), 0, 0),
            "thigh.R": (31 * phase, 0, 2),
            "shin.R": (10 + (swing_knee if phase > 0 or passing else 6), 0, 0),
        }

    walk = []
    for frame, phase, passing, hips_y in [
            (1, 1, 0, -0.035), (8, 0, 1, -0.008), (16, -1, 0, -0.035),
            (23, 0, 1, -0.008), (31, 1, 0, -0.035)]:
        walk.append((frame, walk_pose(phase, passing), hips_y))
    key_action(arm, "walk", walk)


def _box(name, loc, scale, mat):
    bpy.ops.mesh.primitive_cube_add(location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    obj.data.materials.append(mat)
    return obj


def render_previews(arm, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    scene.cycles.device = "CPU"
    scene.render.resolution_x = 720
    scene.render.resolution_y = 720
    world = bpy.data.worlds.new("PreviewWorld")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.9, 0.93, 0.97, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.75
    scene.world = world

    bpy.ops.mesh.primitive_plane_add(size=8, location=(0, 0, 0))
    ground = bpy.context.active_object
    ground.data.materials.append(material("Ground", (0.82, 0.86, 0.92, 1), 0.9))
    chair_mat = material("Chair", (0.25, 0.27, 0.32, 1), 0.8)
    # Chair seat (top ~0.48 m, matching the office) + backrest.
    seat = _box("ChairSeat", (0, 0.04, 0.45), (0.27, 0.25, 0.035), chair_mat)
    back = _box("ChairBack", (0, 0.28, 0.72), (0.24, 0.035, 0.28), chair_mat)
    # Desk slab (top 0.76 m) in front, only for typing previews so hand
    # height/reach over the desk can be judged.
    desk = _box("DeskTop", (0, -0.68, 0.735), (0.62, 0.34, 0.025),
                material("Desk", (0.30, 0.16, 0.07, 1), 0.8))

    bpy.ops.object.camera_add(location=(1.7, -2.6, 1.5))
    cam = bpy.context.active_object
    cam.data.lens = 42
    scene.camera = cam
    bpy.ops.object.light_add(type="AREA", location=(2.5, -2.5, 3.5))
    light = bpy.context.active_object
    light.data.energy = 550
    light.rotation_euler = (Vector((0, 0, 0.9)) - light.location).to_track_quat("-Z", "Y").to_euler()
    bpy.ops.object.light_add(type="AREA", location=(-2.5, -1.5, 2.2))
    fill = bpy.context.active_object
    fill.data.energy = 180
    fill.rotation_euler = (Vector((0, 0, 1.0)) - fill.location).to_track_quat("-Z", "Y").to_euler()

    def shoot(name, clip, frame, cam_loc, target, show_desk=False,
              show_chair=True):
        arm.animation_data.action = bpy.data.actions[clip]
        scene.frame_set(frame)
        seat.hide_render = back.hide_render = not show_chair
        desk.hide_render = not show_desk
        cam.location = cam_loc
        cam.rotation_euler = (Vector(target) - Vector(cam_loc)).to_track_quat(
            "-Z", "Y").to_euler()
        scene.render.filepath = os.path.join(out_dir, f"character-{name}.png")
        bpy.ops.render.render(write_still=True)
        print(f"PREVIEW {name} clip={clip} frame={frame} -> "
              f"{scene.render.filepath}")

    shoot("idle", "idle", 22, (1.7, -2.6, 1.5), (0, 0, 0.82))
    shoot("typing", "typing", 7, (1.7, -2.6, 1.5), (0, -0.1, 0.82),
          show_desk=True)
    shoot("typing-side", "typing", 14, (2.6, -0.25, 1.05), (0, -0.2, 0.75),
          show_desk=True)
    shoot("hands", "typing", 7, (0.72, -1.30, 1.02), (0, -0.42, 0.74),
          show_desk=True)
    shoot("wave", "wave", 23, (1.7, -2.6, 1.55), (0, 0, 0.88))
    shoot("walk", "walk", 1, (1.8, -2.7, 1.55), (0, 0, 0.9), show_chair=False)
    shoot("front", "walk", 8, (0, -3.1, 1.05), (0, 0, 0.92), show_chair=False)
    shoot("profile", "walk", 1, (3.0, -0.35, 1.05), (0, 0, 0.92),
          show_chair=False)
    # Face close-up (seated idle, frame 1): head centre ~z 1.30 seated.
    shoot("face", "idle", 1, (0.42, -0.92, 1.40), (0, -0.02, 1.24))
    shoot("face-front", "idle", 1, (0, -0.95, 1.36), (0, -0.02, 1.26))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    preview_dir = None
    if "--preview" in argv:
        i = argv.index("--preview")
        preview_dir = argv[i + 1]
        argv = argv[:i]
    out = argv[0] if argv else os.path.join(
        REPO, "frontend", "public", "models", "employee.glb")
    out = os.path.abspath(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 30
    scene.frame_start = 1
    scene.frame_end = 91

    parts = join_parts(build_character())
    arm = build_rig(parts)
    build_animations(arm)
    arm.animation_data.action = bpy.data.actions["idle"]
    scene.frame_set(1)

    blend_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "employee.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)

    bpy.ops.export_scene.gltf(
        filepath=out,
        export_format="GLB",
        export_apply=True,
        export_yup=True,
        export_animations=True,
        export_animation_mode="ACTIONS",
        export_skins=True,
    )

    if preview_dir:
        render_previews(arm, os.path.abspath(preview_dir))

    # Verify the exported file itself: re-import and count.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=out)
    dg = bpy.context.evaluated_depsgraph_get()
    tris = 0
    meshes = 0
    mats = set()
    bones = []
    for obj in bpy.context.scene.objects:
        if obj.type == "MESH":
            meshes += 1
            me = obj.evaluated_get(dg).to_mesh()
            me.calc_loop_triangles()
            tris += len(me.loop_triangles)
            mats.update(m.name for m in obj.data.materials if m)
        if obj.type == "ARMATURE":
            bones = sorted(b.name for b in obj.data.bones)
    clips = sorted(a.name for a in bpy.data.actions)
    print(f"RESULT file={out} bytes={os.path.getsize(out)} meshes={meshes} "
          f"tris={tris} clips={','.join(clips)} "
          f"materials={','.join(sorted(mats))} bones={','.join(bones)} "
          f"blend={blend_path}")


try:
    main()
except Exception:
    traceback.print_exc()
    sys.exit(1)
