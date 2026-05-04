[!["Buy Me A Coffee"](docs/coffee.png)](https://ko-fi.com/lowlevel1989)

If you'd like to see updates and active support for this port continue as quickly as possible, consider supporting the project — you can buy me a coffee ☕ to help keep things running!

---

# Face From Cursor Plane (Safe)

**Dynamic Face Builder** is an intuitive tool for **Blender 4.0+** designed to streamline manual face creation in Edit Mode. Instead of navigating complex menus, you can visually connect vertices and build geometry with just a few clicks.

## Key Features
* **Visual Workflow:** See real-time previews of the connections you are making before finalizing the face.
* **Auto-Orientation:** The tool detects your view direction to ensure new faces are created with the correct normals (no inverted faces).
* **Smart Management:** Effortlessly delete vertices, edges, or entire faces without exiting the tool.

---

## Installation
1. Download the `.py` file.
2. In Blender, go to **Edit > Preferences > Add-ons**.
3. Click **Install** and select the downloaded file.
4. Enable the checkbox for **Mesh: Face From Cursor Plane (Safe)**.

---

## Controls and Usage

Once you activate the tool from the Toolbar in **Edit Mode**, use the following controls:

| Action | Control | Description |
| :--- | :--- | :--- |
| **Select Vertex** | Left Click | Select a point to begin drawing or extend the selection. |
| **Create Face** | Left Click (on 1st point) | Closing the loop by clicking the first point creates the face. |
| **Undo Selection** | Right Click (empty space) | Removes the last selected point from your current chain. |
| **Delete Elements** | Right Click (hovering) | **Priority 1:** Deletes selected faces/edges. **Priority 2:** Physically deletes the hovered vertex. |
| **Finish / Exit** | ESC or Enter | Exits the tool and saves your changes. |

---

[!["Previews"](docs/preview.gif)](https://ko-fi.com/lowlevel1989)

## Technical Function Breakdown

For developers or curious users, here is what the script does behind the scenes:

* **invoke and modal:** These functions keep the tool active in "Modal" mode, allowing it to track your mouse movements and clicks in real-time without locking the rest of Blender.
* **update_preview:** Constantly calculates the distance between your mouse and the nearest vertex to highlight it for selection.
* **create_face:** The core engine. It takes your selected vertices, generates a new polygon using bmesh, and automatically flips the normal to face the camera.
* **draw_callback:** Uses the Blender GPU module to draw the lines and dots on your screen. This is a visual overlay and doesn't change your mesh until you confirm.
* **delete_vertex/edge/face:** Safe cleanup functions that allow you to correct mistakes by removing mesh components directly during the drawing process.

---

> **Note:** This tool is context-sensitive and requires you to be in **Edit Mode** with a Mesh object selected. If used in Object Mode, the tool will automatically cancel to prevent errors.
