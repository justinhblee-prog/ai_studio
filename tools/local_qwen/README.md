# Local Qwen try-on (experiment, 2026-12-06)
Qwen-Image-Edit-2509 fp8 + Lightning 4-step LoRA in ComfyUI (127.0.0.1:8188), ~55 s/image on RTX 3070 Ti 8GB.
Pipeline: run_tryon.py (person + garment -> edited image) -> restore_blend.py (human-parser mask; original face/hair/hands/lower body pixels restored, low-frequency colour match to remove halo).
Notes: neutral prompt (do not list buttons/pockets); coats need a coat-specific prompt; bottoms need "replace only lower-body". Pose can drift on coats.
Open: LoRA/weights commercial licence not verified; tested on 1 model, 11 garments only.

## 3D (2026-12-06)
to3d.py -> TRELLIS.2 (8901). render_proj.py projects the 2D try-on photo onto the front of the mesh (fgbox.py makes bbox/mask) so the front looks like the 2D result; usable to about +-50 deg. Face from TRELLIS alone is distorted. Open: arm ghosting, jeans side tone band, white blobs near feet (TRELLIS).
