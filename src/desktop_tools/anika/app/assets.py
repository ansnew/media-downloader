import os
from PIL import Image, ImageTk
from app.config import RESOURCES_DIR

# Rendered sprite height at scale 1.0 (must match layout in pet.py)
BASE_SPRITE_HEIGHT = 220


class AssetManager:
    def __init__(self):
        self.raw_images = {}
        self.scaled_images = {}
        self.tk_images = {}
        self.current_scale = 0.8
        self.load_all()

    def load_all(self):
        # Load processed transparent images from resources folder
        self.image_files = {
            "idle": "idle.png",
            "dragged": "dragged.png",
            "action": "action.png",
            "sleeping": "sleeping.png",
            "happy": "happy.png",
            "study": "study.png",
            "tea": "tea.png",
            "broom": "broom.png",
            "blush": "blush.png",
            "laugh": "laugh.png",
            "shocked": "shocked.png",
            "peek": "peek.png",
            "focus": "focus.png",
            "waving": "waving.png",
            "crying": "crying.png",
            "eating": "eating.png"
        }
        


        # Legacy full-frame walk images (used as animated alternating frames)
        self.image_files["walk1"] = "walk1.png"
        self.image_files["walk2"] = "walk2.png"
            
        # Load sliced dancing cycle frames
        for i in range(4):
            self.image_files[f"dance_{i}"] = f"dance_{i}.png"

        # Static dance pose (used as opening frame before cycle begins)
        self.image_files["dance_static"] = "dance.png"

        # Auto-discover any other PNGs in the resources folder (custom sprites).
        # A file named name.png becomes key "name"; numbered frames such as
        # name_0.png, name_1.png, ... load the same way, so new renders can be
        # dropped in without code changes.
        for entry in sorted(os.listdir(RESOURCES_DIR)):
            stem, ext = os.path.splitext(entry)
            if ext.lower() != ".png" or not stem:
                continue
            if stem not in self.image_files:
                self.image_files[stem] = entry

        for key, filename in self.image_files.items():
            path = os.path.join(RESOURCES_DIR, filename)
            if os.path.exists(path):
                try:
                    self.raw_images[key] = Image.open(path)
                    if os.environ.get("ANIKA_DEBUG", "").strip().lower() in ("1", "true", "yes"):
                        print(f"Loaded asset: {key} ({self.raw_images[key].size})")
                except Exception as e:
                    if os.environ.get("ANIKA_DEBUG", "").strip().lower() in ("1", "true", "yes"):
                        print(f"Error loading asset {key} from {path}: {e}")
            elif os.environ.get("ANIKA_DEBUG", "").strip().lower() in ("1", "true", "yes"):
                print(f"Warning: Asset file not found: {path}")

    def get_image(self, key, scale=0.8, flip_horizontal=False, squash_x=1.0, squash_y=1.0, angle=0.0):
        # Quantize squash (0.04 steps) and rotation angle (1.5 deg steps) to stay smooth while keeping cache small
        sx = round(float(squash_x) * 25) / 25
        sy = round(float(squash_y) * 25) / 25
        clamped_angle = max(-15.0, min(15.0, float(angle)))
        q_angle = round(clamped_angle / 1.5) * 1.5
        if abs(q_angle) < 0.75:
            q_angle = 0.0

        # Cache key based on state, scale, direction, squash, and tilt angle
        cache_key = (key, scale, flip_horizontal, sx, sy, q_angle)
        if cache_key in self.tk_images:
            return self.tk_images[cache_key]

        # Cap cache size so long sessions with varied angles/squashes stay lightweight
        if len(self.tk_images) > 480:
            self.tk_images.clear()

        # Load raw image
        raw_img = self.raw_images.get(key)
        if not raw_img:
            # Return placeholder or first available
            if self.raw_images:
                raw_img = list(self.raw_images.values())[0]
            else:
                return None

        # Calculate new size (base size is around 180px height)
        # We preserve aspect ratio
        w, h = raw_img.size
        aspect = w / h

        base_height = BASE_SPRITE_HEIGHT
        target_height = int(base_height * scale * sy)
        target_width = int(base_height * scale * aspect * sx)

        # Avoid zero dimensions
        target_width = max(10, target_width)
        target_height = max(10, target_height)

        # Scale image
        scaled_img = raw_img.resize((target_width, target_height), Image.Resampling.LANCZOS)

        # Flip when facing right (sprites face left in source art)
        if flip_horizontal:
            scaled_img = scaled_img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)

        # Apply subtle lean/sway rotation before alpha thresholding
        if q_angle != 0.0:
            scaled_img = scaled_img.rotate(
                q_angle,
                resample=Image.Resampling.BICUBIC,
                expand=True,
                fillcolor=(0, 0, 0, 0),
            )

        # Threshold the alpha channel to 1-bit (0 or 255) to prevent semi-transparency.
        # This is critical in Tkinter on Windows because any pixel with alpha 1-254
        # is blended with the window trans_color, causing dark/noisy edge halos.
        if scaled_img.mode == "RGBA":
            r, g, b, a = scaled_img.split()
            # Threshold at 128: alpha >= 128 becomes 255, < 128 becomes 0
            a = a.point(lambda p: 255 if p >= 128 else 0)
            scaled_img = Image.merge("RGBA", (r, g, b, a))

        # Convert to Tkinter PhotoImage
        tk_img = ImageTk.PhotoImage(scaled_img)
        self.tk_images[cache_key] = tk_img

        return tk_img

    def frame_count(self, prefix):
        """Count loaded animation frames named prefix_0, prefix_1, ..."""
        count = 0
        while f"{prefix}_{count}" in self.raw_images:
            count += 1
        return count

    def clear_cache(self):
        self.tk_images.clear()
