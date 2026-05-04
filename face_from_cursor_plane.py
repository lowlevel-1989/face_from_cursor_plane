bl_info = {
    "name": "Face From Cursor Plane (Safe)",
    "author": "Vinicio Valbuena (lowlevel.1989)",
    "version": (1, 3),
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

        self._handle = bpy.types.SpaceView3D.draw_handler_add(
            self.draw_callback, (context,), 'WINDOW', 'POST_PIXEL'
        )

        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        context.area.tag_redraw()

        if event.type == 'MOUSEMOVE':
            self.mouse_pos = (event.mouse_region_x, event.mouse_region_y)
            self.update_preview(context)
            return {'RUNNING_MODAL'}

        elif event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            if self.hovered_vert is not None:
                if len(self.selected_verts) >= 3 and self.hovered_vert == self.selected_verts[0]:
                    self.create_face(context)
                    self.selected_verts.clear()
                else:
                    if not self.selected_verts or self.hovered_vert != self.selected_verts[-1]:
                        if self.hovered_vert not in self.selected_verts:
                            self.selected_verts.append(self.hovered_vert)
            return {'RUNNING_MODAL'}

        elif event.type == 'RIGHTMOUSE' and event.value == 'PRESS':
            if self.hovered_vert is not None:
                # Prioridad 1: Borrar Cara o Edge si hay selección previa
                if self.selected_verts:
                    if self.hovered_vert == self.selected_verts[0] and len(self.selected_verts) >= 3:
                        if self.delete_face(context):
                            self.selected_verts.clear()
                            return {'RUNNING_MODAL'}
                    
                    if self.hovered_vert != self.selected_verts[-1]:
                        if self.delete_edge(context, self.selected_verts[-1], self.hovered_vert):
                            self.selected_verts.clear()
                            return {'RUNNING_MODAL'}

                # Prioridad 2: Borrar el vértice físico
                self.delete_vertex(context, self.hovered_vert)
                if self.hovered_vert in self.selected_verts:
                    self.selected_verts.remove(self.hovered_vert)
                self.hovered_vert = None
                
            elif self.selected_verts:
                self.selected_verts.pop()
            return {'RUNNING_MODAL'}

        elif event.type in {'ESC', 'RET'}:
            self.finish(context)
            return {'FINISHED'}

        return {'RUNNING_MODAL'}

    def delete_vertex(self, context, v_idx):
        """Elimina el vértice del mesh"""
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        if v_idx < len(bm.verts):
            v = bm.verts[v_idx]
            bm.verts.remove(v)
            bmesh.update_edit_mesh(obj.data)
            return True
        return False

    def delete_edge(self, context, v1_idx, v2_idx):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        try:
            v1, v2 = bm.verts[v1_idx], bm.verts[v2_idx]
            edge = bm.edges.get((v1, v2))
            if edge:
                bm.edges.remove(edge)
                bmesh.update_edit_mesh(obj.data)
                return True
        except: pass
        return False

    def finish(self, context):
        if hasattr(self, '_handle'):
            bpy.types.SpaceView3D.draw_handler_remove(self._handle, 'WINDOW')
        context.space_data.overlay.show_face_orientation = self.original_face_orientation
        context.area.tag_redraw()

    def update_preview(self, context):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        region = context.region
        rv3d = context.space_data.region_3d
        mouse = Vector(self.mouse_pos)
        closest_dist = 60.0 
        self.hovered_vert = None
        for v in bm.verts:
            world_co = obj.matrix_world @ v.co
            co2d = view3d_utils.location_3d_to_region_2d(region, rv3d, world_co)
            if co2d:
                dist = (co2d - mouse).length
                if dist < closest_dist:
                    closest_dist = dist
                    self.hovered_vert = v.index

    def create_face(self, context):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        try:
            verts = [bm.verts[i] for i in self.selected_verts]
            face = bm.faces.new(verts)
            rv3d = context.space_data.region_3d
            view_dir = rv3d.view_matrix.inverted().to_3x3() @ Vector((0, 0, 1))
            face.normal_update()
            if face.normal.dot(view_dir) < 0: face.normal_flip()
            bmesh.update_edit_mesh(obj.data)
        except: pass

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
                    return True
        return False

    def draw_callback(self, context):
        obj = context.edit_object
        if not obj: return
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        region = context.region
        rv3d = context.space_data.region_3d
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        gpu.state.blend_set('ALPHA')

        def draw_dot(co2d, color, size):
            points = [(co2d.x - size, co2d.y - size), (co2d.x + size, co2d.y - size),
                      (co2d.x - size, co2d.y + size), (co2d.x + size, co2d.y + size)]
            batch = batch_for_shader(shader, 'TRI_STRIP', {"pos": points})
            shader.bind()
            shader.uniform_float("color", color)
            batch.draw(shader)

        selected_coords = []
        for idx in self.selected_verts:
            if idx < len(bm.verts):
                v_co2d = view3d_utils.location_3d_to_region_2d(region, rv3d, obj.matrix_world @ bm.verts[idx].co)
                if v_co2d: selected_coords.append(v_co2d)
        
        if selected_coords:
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
            if h_co:
                color = (0.0, 1.0, 0.0, 1.0)
                draw_dot(h_co, color, 6)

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
