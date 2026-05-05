bl_info = {
    "name": "Face From Cursor Plane (Safe)",
    "author": "Vinicio Valbuena (lowlevel.1989)",
    "version": (1, 5),
    "blender": (4, 0, 0),
    "category": "Mesh",
}

import bpy
import bmesh
import gpu
from mathutils import Vector
from bpy.types import Operator
from gpu_extras.batch import batch_for_shader
from bpy_extras import view3d_utils

class MESH_OT_face_from_cursor(Operator):
    bl_idname = "mesh.face_from_cursor_plane_safe"
    bl_label = "Dynamic Face Builder"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        if context.object.mode != 'EDIT':
            return {'CANCELLED'}

        self.original_face_orientation = context.space_data.overlay.show_face_orientation
        context.space_data.overlay.show_face_orientation = True

        self.mouse_pos = (event.mouse_region_x, event.mouse_region_y)
        self.selected_verts = [] 
        self.hovered_vert = None 
        
        self.hovered_face_idx = None 
        self.hovered_face_is_inverted = False
        
        self.quad_preview_mode = False
        self.preview_quad_coords = []
        self.preview_auto_fill_indices = []
        self.use_existing_hover_vert = False

        self._handle = bpy.types.SpaceView3D.draw_handler_add(
            self.draw_callback, (context,), 'WINDOW', 'POST_PIXEL'
        )

        bpy.ops.ed.undo_push(message="Start Dynamic Face Builder")

        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def ensure_face_logic(self, bm, verts, view_dir):
        face = bm.faces.get(verts)
        if face:
            face.normal_update()
            if face.normal.dot(view_dir) < 0:
                face.normal_flip()
                return True, "Flip Face"
        else:
            face = bm.faces.new(verts)
            face.normal_update()
            if face.normal.dot(view_dir) < 0:
                face.normal_flip()
            return True, "Create Face"
        return False, ""

    def modal(self, context, event):
        context.area.tag_redraw()

        if event.type == 'Z' and event.value == 'PRESS' and (event.ctrl or event.oskey):
            if event.shift:
                bpy.ops.ed.redo()
            else:
                bpy.ops.ed.undo()
            
            self.selected_verts.clear()
            self.hovered_vert = None
            self.hovered_face_idx = None
            self.hovered_face_is_inverted = False
            self.quad_preview_mode = False
            self.preview_quad_coords.clear()
            self.preview_auto_fill_indices.clear()
            
            self.update_preview(context)
            return {'RUNNING_MODAL'}

        if event.type == 'MOUSEMOVE':
            self.mouse_pos = (event.mouse_region_x, event.mouse_region_y)
            self.update_preview(context)
            return {'RUNNING_MODAL'}

        elif event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            if self.quad_preview_mode:
                new_vert_idx = None
                if self.preview_auto_fill_indices:
                    self.create_face_from_indices(context, self.preview_auto_fill_indices)
                    new_vert_idx = self.hovered_vert
                else:
                    new_vert_idx = self.create_view_aligned_quad(context)
                
                self.selected_verts.clear()
                if new_vert_idx is not None:
                    self.selected_verts.append(new_vert_idx)
                
                self.quad_preview_mode = True
                self.preview_quad_coords.clear()
                self.preview_auto_fill_indices.clear()
                
                self.update_preview(context)
                return {'RUNNING_MODAL'}

            if self.hovered_vert is not None:
                if self.selected_verts and self.hovered_vert == self.selected_verts[-1]:
                    if len(self.selected_verts) == 2:
                        if self.create_edge(context, self.selected_verts[0], self.selected_verts[1]):
                            self.selected_verts.clear()
                            return {'RUNNING_MODAL'}

                    self.quad_preview_mode = True
                    self.update_preview(context)
                    return {'RUNNING_MODAL'}

                if len(self.selected_verts) >= 3 and self.hovered_vert == self.selected_verts[0]:
                    self.create_face(context)
                    self.selected_verts.clear()
                else:
                    if not self.selected_verts or self.hovered_vert != self.selected_verts[-1]:
                        if self.hovered_vert not in self.selected_verts:
                            self.selected_verts.append(self.hovered_vert)
            return {'RUNNING_MODAL'}

        elif event.type == 'RIGHTMOUSE' and event.value == 'PRESS':
            if self.quad_preview_mode:
                self.quad_preview_mode = False
                self.preview_quad_coords.clear()
                self.preview_auto_fill_indices.clear()
                return {'RUNNING_MODAL'}

            if self.hovered_vert is not None:
                if self.selected_verts:
                    if self.hovered_vert == self.selected_verts[0] and len(self.selected_verts) >= 3:
                        if self.delete_face(context):
                            self.selected_verts.clear()
                            return {'RUNNING_MODAL'}
                    
                    if self.hovered_vert != self.selected_verts[-1]:
                        if self.delete_edge(context, self.selected_verts[-1], self.hovered_vert):
                            self.selected_verts.clear()
                            return {'RUNNING_MODAL'}

                self.delete_vertex(context, self.hovered_vert)
                if self.hovered_vert in self.selected_verts:
                    self.selected_verts.remove(self.hovered_vert)
                self.hovered_vert = None
                
            elif self.hovered_face_idx is not None:
                if self.flip_hovered_face(context):
                    self.update_preview(context)
                    return {'RUNNING_MODAL'}

            elif self.selected_verts:
                self.selected_verts.pop()
            return {'RUNNING_MODAL'}

        elif event.type in {'ESC', 'RET'}:
            self.finish(context)
            return {'FINISHED'}

        return {'RUNNING_MODAL'}

    def create_face_from_indices(self, context, indices):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        try:
            verts = [bm.verts[i] for i in indices]
            rv3d = context.space_data.region_3d
            view_dir = rv3d.view_matrix.inverted().to_3x3() @ Vector((0, 0, 1))
            
            success, msg = self.ensure_face_logic(bm, verts, view_dir)
            if success:
                bmesh.update_edit_mesh(obj.data)
                bpy.ops.ed.undo_push(message=msg)
        except Exception as e: print(e)

    def create_view_aligned_quad(self, context):
        if len(self.preview_quad_coords) != 4: return None
        
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()

        matrix_world_inv = obj.matrix_world.inverted()
        v0 = bm.verts[self.selected_verts[-1]]

        v1 = bm.verts.new(matrix_world_inv @ self.preview_quad_coords[1])
        if self.use_existing_hover_vert and self.hovered_vert is not None:
            v2 = bm.verts[self.hovered_vert]
        else:
            v2 = bm.verts.new(matrix_world_inv @ self.preview_quad_coords[2])
        v3 = bm.verts.new(matrix_world_inv @ self.preview_quad_coords[3])

        try:
            verts = (v0, v1, v2, v3)
            rv3d = context.space_data.region_3d
            view_dir = rv3d.view_matrix.inverted().to_3x3() @ Vector((0, 0, 1))
            
            success, msg = self.ensure_face_logic(bm, verts, view_dir)
            if success:
                bm.verts.index_update()
                v2_idx = v2.index
                bmesh.update_edit_mesh(obj.data)
                bpy.ops.ed.undo_push(message=msg)
                return v2_idx
        except: return None

    def create_face(self, context):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        try:
            verts = [bm.verts[i] for i in self.selected_verts]
            rv3d = context.space_data.region_3d
            view_dir = rv3d.view_matrix.inverted().to_3x3() @ Vector((0, 0, 1))
            
            success, msg = self.ensure_face_logic(bm, verts, view_dir)
            if success:
                bmesh.update_edit_mesh(obj.data)
                bpy.ops.ed.undo_push(message=msg)
        except: pass

    def create_edge(self, context, v1_idx, v2_idx):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        try:
            v1, v2 = bm.verts[v1_idx], bm.verts[v2_idx]
            if not bm.edges.get((v1, v2)):
                bm.edges.new((v1, v2))
                bmesh.update_edit_mesh(obj.data)
                bpy.ops.ed.undo_push(message="Create Edge")
                return True
        except: pass
        return False

    def delete_vertex(self, context, v_idx):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        if v_idx < len(bm.verts):
            v = bm.verts[v_idx]
            try:
                bmesh.ops.dissolve_verts(bm, verts=[v])
                if v.is_valid: bm.verts.remove(v)
            except:
                if v.is_valid: bm.verts.remove(v)
            bmesh.update_edit_mesh(obj.data)
            bpy.ops.ed.undo_push(message="Delete Vertex")
            return True
        return False

    def delete_edge(self, context, v1_idx, v2_idx):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        try:
            edge = bm.edges.get((bm.verts[v1_idx], bm.verts[v2_idx]))
            if edge:
                bm.edges.remove(edge)
                bmesh.update_edit_mesh(obj.data)
                bpy.ops.ed.undo_push(message="Delete Edge")
                return True
        except: pass
        return False

    def delete_face(self, context):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        target_indices = set(self.selected_verts)
        for face in list(bm.faces):
            if len(face.verts) == len(target_indices):
                if set(v.index for v in face.verts) == target_indices:
                    bm.faces.remove(face)
                    bmesh.update_edit_mesh(obj.data)
                    bpy.ops.ed.undo_push(message="Delete Face")
                    return True
        return False

    def flip_hovered_face(self, context):
        if self.hovered_face_idx is None: 
            return False
        
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.faces.ensure_lookup_table()
        
        if self.hovered_face_idx < len(bm.faces):
            face = bm.faces[self.hovered_face_idx]
            face.normal_flip()
            bmesh.update_edit_mesh(obj.data)
            bpy.ops.ed.undo_push(message="Flip Hovered Face")
            return True
        return False

    def finish(self, context):
        if hasattr(self, '_handle'):
            bpy.types.SpaceView3D.draw_handler_remove(self._handle, 'WINDOW')
        context.space_data.overlay.show_face_orientation = self.original_face_orientation
        context.area.tag_redraw()

    def get_fill_loop(self, bm, v_start_idx, v_end_idx):
        v_start, v_end = bm.verts[v_start_idx], bm.verts[v_end_idx]
        for e1 in v_start.link_edges:
            v_a = e1.other_vert(v_start)
            if v_a == v_end: continue
            for e2 in v_a.link_edges:
                v_b = e2.other_vert(v_a)
                if v_b in (v_start, v_end): continue
                for e3 in v_b.link_edges:
                    if e3.other_vert(v_b) == v_end:
                        verts_set = {v_start, v_a, v_b, v_end}
                        if not any(set(f.verts) == verts_set for f in v_start.link_faces):
                            return [v_start.index, v_a.index, v_b.index, v_end.index]
        for e1 in v_start.link_edges:
            v_a = e1.other_vert(v_start)
            if v_a == v_end: continue
            for e2 in v_a.link_edges:
                if e2.other_vert(v_a) == v_end:
                    verts_set = {v_start, v_a, v_end}
                    if not any(set(f.verts) == verts_set for f in v_start.link_faces):
                        return [v_start.index, v_a.index, v_end.index]
        return []

    def point_in_polygon(self, point, polygon):
        x, y = point
        inside = False
        n = len(polygon)
        p1x, p1y = polygon[0]
        for i in range(1, n + 1):
            p2x, p2y = polygon[i % n]
            if y > min(p1y, p2y):
                if y <= max(p1y, p2y):
                    if x <= max(p1x, p2x):
                        if p1y != p2y:
                            xints = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                        if p1x == p2x or x <= xints:
                            inside = not inside
            p1x, p1y = p2x, p2y
        return inside

    def update_preview(self, context):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        region, rv3d = context.region, context.space_data.region_3d
        mouse = Vector(self.mouse_pos)
        
        closest_dist = 60.0 
        self.hovered_vert = None
        self.hovered_face_idx = None 
        self.hovered_face_is_inverted = False
        
        for v in bm.verts:
            world_co = obj.matrix_world @ v.co
            co2d = view3d_utils.location_3d_to_region_2d(region, rv3d, world_co)
            if co2d:
                dist = (co2d - mouse).length
                if dist < closest_dist:
                    closest_dist, self.hovered_vert = dist, v.index

        if self.hovered_vert is None and not self.quad_preview_mode:
            mouse_pt = (mouse.x, mouse.y)
            closest_face_dist = float('inf')
            view_origin = rv3d.view_matrix.inverted().translation
            
            for f in bm.faces:
                poly_2d = []
                for v in f.verts:
                    co2d = view3d_utils.location_3d_to_region_2d(region, rv3d, obj.matrix_world @ v.co)
                    if co2d:
                        poly_2d.append((co2d.x, co2d.y))
                
                if len(poly_2d) == len(f.verts) and len(poly_2d) >= 3:
                    if self.point_in_polygon(mouse_pt, poly_2d):
                        f_center_3d = obj.matrix_world @ f.calc_center_median()
                        dist_to_cam = (f_center_3d - view_origin).length
                        
                        if dist_to_cam < closest_face_dist:
                            closest_face_dist = dist_to_cam
                            self.hovered_face_idx = f.index

            if self.hovered_face_idx is not None:
                face = bm.faces[self.hovered_face_idx]
                view_dir = rv3d.view_matrix.inverted().to_3x3() @ Vector((0, 0, 1))
                self.hovered_face_is_inverted = face.normal.dot(view_dir) < 0

        self.preview_auto_fill_indices, self.preview_quad_coords = [], []
        self.use_existing_hover_vert = False

        if self.quad_preview_mode and self.selected_verts:
            v0_idx = self.selected_verts[-1]
            if v0_idx < len(bm.verts):
                v0_co = obj.matrix_world @ bm.verts[v0_idx].co
                if self.hovered_vert is not None and self.hovered_vert != v0_idx:
                    self.use_existing_hover_vert = True
                    loop = self.get_fill_loop(bm, v0_idx, self.hovered_vert)
                    if loop:
                        self.preview_auto_fill_indices = loop
                        return
                    m_co = obj.matrix_world @ bm.verts[self.hovered_vert].co
                else:
                    self.use_existing_hover_vert = False
                    m_co = view3d_utils.region_2d_to_location_3d(region, rv3d, mouse, v0_co)

                if m_co:
                    view_inv = rv3d.view_matrix.inverted().to_3x3()
                    right, up = view_inv @ Vector((1, 0, 0)), view_inv @ Vector((0, 1, 0))
                    delta = m_co - v0_co
                    x_dist, y_dist = delta.dot(right), delta.dot(up)
                    self.preview_quad_coords = [v0_co, v0_co + right * x_dist, m_co, v0_co + up * y_dist]

    def draw_callback(self, context):
        obj = context.edit_object
        if not obj: return
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        region, rv3d = context.region, context.space_data.region_3d
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        gpu.state.blend_set('ALPHA')

        def draw_dot(co2d, color, size):
            points = [(co2d.x-size, co2d.y-size), (co2d.x+size, co2d.y-size), (co2d.x-size, co2d.y+size), (co2d.x+size, co2d.y+size)]
            batch = batch_for_shader(shader, 'TRI_STRIP', {"pos": points})
            shader.bind()
            shader.uniform_float("color", color)
            batch.draw(shader)

        if self.quad_preview_mode:
            p_indices = self.preview_auto_fill_indices if self.preview_auto_fill_indices else None
            coords = [obj.matrix_world @ bm.verts[i].co for i in p_indices] if p_indices else self.preview_quad_coords
            if coords:
                preview_2d = [view3d_utils.location_3d_to_region_2d(region, rv3d, c) for c in coords]
                if all(preview_2d):
                    batch_tris = batch_for_shader(shader, 'TRI_FAN', {"pos": preview_2d})
                    shader.bind()
                    color = (0.0, 1.0, 0.5, 0.3) if p_indices else (0.2, 0.8, 1.0, 0.2)
                    shader.uniform_float("color", color)
                    batch_tris.draw(shader)
                    batch_lines = batch_for_shader(shader, 'LINE_STRIP', {"pos": preview_2d + [preview_2d[0]]})
                    shader.uniform_float("color", (color[0], color[1], color[2], 0.8))
                    batch_lines.draw(shader)

        if not self.quad_preview_mode and self.hovered_vert is None and self.hovered_face_idx is not None:
            bm.faces.ensure_lookup_table()
            if self.hovered_face_idx < len(bm.faces):
                face = bm.faces[self.hovered_face_idx]
                coords = [obj.matrix_world @ v.co for v in face.verts]
                preview_2d = [view3d_utils.location_3d_to_region_2d(region, rv3d, c) for c in coords]
                
                if all(preview_2d):
                    if self.hovered_face_is_inverted:
                        fill_color = (1.0, 1.0, 0.0, 0.4)
                        line_color = (1.0, 1.0, 0.0, 0.9)
                    else:
                        fill_color = (0.3, 1.0, 0.3, 0.4)
                        line_color = (0.3, 1.0, 0.3, 0.9)

                    batch_tris = batch_for_shader(shader, 'TRI_FAN', {"pos": preview_2d})
                    shader.bind()
                    shader.uniform_float("color", fill_color) 
                    batch_tris.draw(shader)
                    
                    batch_lines = batch_for_shader(shader, 'LINE_STRIP', {"pos": preview_2d + [preview_2d[0]]})
                    shader.uniform_float("color", line_color)
                    batch_lines.draw(shader)

        selected_coords = []
        for idx in self.selected_verts:
            if idx < len(bm.verts):
                v_co2d = view3d_utils.location_3d_to_region_2d(region, rv3d, obj.matrix_world @ bm.verts[idx].co)
                if v_co2d: selected_coords.append(v_co2d)
        
        if selected_coords and not self.quad_preview_mode:
            line_points = list(selected_coords)
            if self.hovered_vert is not None and self.hovered_vert < len(bm.verts):
                h_co = view3d_utils.location_3d_to_region_2d(region, rv3d, obj.matrix_world @ bm.verts[self.hovered_vert].co)
                if h_co: line_points.append(h_co)
            if len(line_points) > 1:
                batch = batch_for_shader(shader, 'LINE_STRIP', {"pos": line_points})
                shader.bind()
                shader.uniform_float("color", (0.2, 0.8, 1.0, 0.6))
                batch.draw(shader)

        for i, co in enumerate(selected_coords):
            draw_dot(co, (0.2, 0.8, 1.0, 1.0), 7 if i == 0 else 4)

        if self.hovered_vert is not None and self.hovered_vert < len(bm.verts):
            h_co = view3d_utils.location_3d_to_region_2d(region, rv3d, obj.matrix_world @ bm.verts[self.hovered_vert].co)
            if h_co: draw_dot(h_co, (0.0, 1.0, 0.0, 1.0), 6)

class MyTool(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'EDIT_MESH'
    bl_idname = "my_addon.face_builder"
    bl_label = "Face From Cursor Plane"
    bl_icon = "ops.generic.select_circle"
    bl_keymap = (("mesh.face_from_cursor_plane_safe", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),)

def register():
    bpy.utils.register_class(MESH_OT_face_from_cursor)
    bpy.utils.register_tool(MyTool, separator=True, group=True)

def unregister():
    bpy.utils.unregister_tool(MyTool)
    bpy.utils.unregister_class(MESH_OT_face_from_cursor)

if __name__ == "__main__":
    register()
