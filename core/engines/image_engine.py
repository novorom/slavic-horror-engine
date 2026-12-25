from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

from core.director import director_enabled

from core.config import ProjectConfig
from core.models.story import Story
from core.providers.base import ImageProvider
from core.providers.cloudflare_hero import motif_from_prompt
from core.utils.image import verify_image


class ImageEngine:
    def __init__(self, config: ProjectConfig, provider: ImageProvider, logger: logging.Logger):
        self.config = config
        self.provider = provider
        self.logger = logger
        self.image_dir = config.paths.cache / "images"
        self.image_dir.mkdir(parents=True, exist_ok=True)

    def generate_scene_images(self, story: Story) -> list[Path]:
        expected_indices = list(range(1, len(story.scenes) + 1))
        if not expected_indices or [scene.index for scene in story.scenes] != expected_indices:
            raise RuntimeError("Story scenes must have consecutive indices starting at one")

        opening_prompt = (story.opening_image_prompt if director_enabled() else "") or (
            f"Opening establishing shot for {story.monster}, {story.scenes[0].image_prompt}"
        )
        paths = [self._generate_checked(opening_prompt, self.image_dir / "scene_00.jpg")]
        for scene in story.scenes:
            output = self.image_dir / f"scene_{scene.index:02}.jpg"
            self.logger.info("Generating image %s/%s", scene.index, len(story.scenes))
            paths.append(self._generate_checked(scene.image_prompt, output))

        # Generate final question slide with monster face and name
        final_output = self.image_dir / f"scene_{len(story.scenes) + 1:02}.jpg"
        final_prompt = (story.ending_image_prompt if director_enabled() else "") or (
            f"Close-up portrait of {story.monster} from slavic folklore, "
            f"terrifying face, eye contact, intense stare, "
            f"photorealistic horror, cinematic lighting, "
            f"dark atmosphere, vertical composition, no text"
        )
        self.logger.info("Generating final question slide with monster portrait")
        self._generate_checked(final_prompt, final_output)
        paths.append(final_output)
        if len({self._visual_digest(path) for path in paths}) != len(paths):
            raise RuntimeError("Two scenes received the same illustration; refusing to publish")

        # Keep a complete validated local episode even if the optional provider refuses.
        hero = getattr(self, "hero_provider", None)
        if hero is not None:
            self._try_hero_upgrades(hero, paths, opening_prompt, final_prompt)

        # New narrative endings let the payoff picture breathe; legacy cards keep the label.
        if director_enabled() and story.ending_image_prompt:
            return paths

        # Add monster name text to final slide
        try:
            img = Image.open(final_output)
            draw = ImageDraw.Draw(img)
            
            # Try to use a bold font
            try:
                font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 80)
            except:
                try:
                    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 80)
                except:
                    font = ImageFont.load_default()
            
            # Calculate text position (center)
            text = story.monster.upper()
            bbox = draw.textbbox((0, 0), text, font=font)
            text_width = bbox[2] - bbox[0]
            text_height = bbox[3] - bbox[1]
            
            width, height = img.size
            x = (width - text_width) // 2
            y = (height - text_height) // 2
            
            # Add text shadow
            draw.text((x + 3, y + 3), text, font=font, fill=(0, 0, 0, 255))
            # Add main text (white with red glow effect)
            draw.text((x, y), text, font=font, fill=(255, 255, 255, 255))
            
            img.save(final_output)
            self.logger.info("Added monster name to final question slide")
        except Exception as e:
            self.logger.warning("Failed to add monster name to final slide: %s", e)
        
        
        return paths

    def generate_thumbnail(self, story: Story) -> Path:
        output = self.config.paths.output / "thumbnail.jpg"
        prompt = (
            f"Terrifying close-up of {story.monster}, eye contact, most frightening moment, "
            "photorealistic horror thumbnail, vertical composition, no text"
        )
        return self._generate_checked(prompt, output)

    def _generate_checked(self, prompt: str, output: Path) -> Path:
        generated = self.provider.generate_image(prompt, output)
        self._validate_frame(generated)
        return generated

    def _validate_frame(self, generated: Path) -> None:
        if not verify_image(generated, self.config.video.size):
            raise RuntimeError(f"Missing, unreadable or wrong-size illustration: {generated.name}")
        with Image.open(generated) as image:
            preview = image.convert("L").resize((64, 64), Image.Resampling.BOX)
            if preview.getextrema()[1] - preview.getextrema()[0] < 6:
                raise RuntimeError(f"Blank or nearly uniform illustration: {generated.name}")

    @staticmethod
    def _preview(path):
        with Image.open(path) as image:
            return image.convert("RGB").resize((32, 32), Image.Resampling.BOX)

    @staticmethod
    def _same_scene(left, right):
        # Catch visually identical JPEG re-encodes, not just bit-identical pixels.
        diff = ImageChops.difference(left, right)
        return max(ImageStat.Stat(diff).mean) <= 2 and max(hi for _, hi in diff.getextrema()) <= 16

    def _try_hero_upgrades(self, hero, paths, opening_prompt, ending_prompt):
        try:
            previews = {path: self._preview(path) for path in paths}
            for slot, prompt, output in (("opening", opening_prompt, paths[0]),
                                         ("ending", ending_prompt, paths[-1])):
                motif = motif_from_prompt(prompt)
                if motif is None:
                    continue  # No matching public prop: no transmission, no quota used.
                image = hero.try_frame(slot, motif)
                if image is None:
                    return  # A failed attempt is never repeated, even in a different slot.
                with NamedTemporaryFile(dir=output.parent, suffix=".jpg", delete=False) as tmp:
                    candidate = Path(tmp.name)
                try:
                    image.save(candidate, quality=95, optimize=True)
                    self._validate_frame(candidate)
                    preview = self._preview(candidate)
                    if any(self._same_scene(preview, existing) for existing in previews.values()):
                        raise ValueError("duplicate optional illustration")
                    # All fallible quality checks happen before replacing the known-good local JPEG.
                    candidate.replace(output)
                    previews[output] = preview
                finally:
                    candidate.unlink(missing_ok=True)
        except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
            self.logger.warning("Optional hero rejected; keeping verified local illustrations.")

    @staticmethod
    def _visual_digest(path: Path) -> str:
        with Image.open(path) as image:
            return hashlib.sha256(image.convert("RGB").tobytes()).hexdigest()
