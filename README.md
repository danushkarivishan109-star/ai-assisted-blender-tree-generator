# ai-assisted-blender-tree-generator
Procedural 3D tree generator for Blender 4.5.3 LTS using Python (bpy &amp; bmesh), built with an AI-assisted VS Code + Cline workflow.
# Procedural 3D Tree Generator (AI-Assisted Blender Pipeline)

An experimental 3D procedural tree generator built for **Blender 4.5.3 LTS** using Python (`bpy` and `bmesh`), developed through an **AI-assisted coding workflow** (VS Code + Cline + Groq LLM API).

![Procedural Tree Render](renders/tree_render.png)

## 🛠️ Development Workflow & My Role
This project explores how AI coding agents can accelerate 3D procedural asset generation and technical art pipelines:
- **AI-Assisted Prototyping:** Used **VS Code** with the **Cline** autonomous coding agent powered by **Groq API** to scaffold the initial `bpy` geometry and shader node trees.
- **Debugging & Blender 4.5 Compatibility:** Troubleshot Blender API errors (such as `ShaderNodeVectorTransform` socket indexing, `Bump` node outputs, and Blender 4.5 material settings) and fixed mesh ring orientation logic.
- **Cloud Rendering Pipeline:** Configured headless Cycles GPU rendering on **Google Colab** to render the final scene.

## ✨ Features
- **Procedural Geometry:** Stack-based branching system with randomized spread, tapering cross-section rings, root flare, and merged leaf clusters.
- **100% Procedural Materials:** Node-based bark (Noise, Voronoi, Ambient Occlusion, Bump) and foliage shaders with zero external image textures.
- **Automated Scene Setup:** Generates ground plane, Sun/Sky lighting, and a tracked camera automatically.

## 🚀 How to Run
1. Open **Blender 4.5+**.
2. Go to the **Scripting** workspace and open `generate_tree.py`.
3. Click **Run Script** (or run headless via terminal: `blender --background --python generate_tree.py`).
