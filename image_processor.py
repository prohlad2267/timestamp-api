from PIL import Image, ImageDraw, ImageFont
import piexif
from datetime import datetime
import io
import os

class ImageProcessor:
    def __init__(self):
        pass

    def process_image(self, image_path: str, date_str: str) -> bytes:
        """
        Process image: modify EXIF metadata and add date watermark
        Args:
            image_path: Path to the image file
            date_str: Date string in format DD-MM-YY
        Returns:
            Processed image as bytes
        """
        # Open image
        img = Image.open(image_path)

        # Convert to RGB if necessary (for PNG with transparency)
        if img.mode in ('RGBA', 'LA', 'P'):
            background = Image.new('RGB', img.size, (255, 255, 255))
            if img.mode == 'P':
                img = img.convert('RGBA')
            background.paste(img, mask=img.split()[-1] if img.mode in ('RGBA', 'LA') else None)
            img = background

        # Parse date
        try:
            date_obj = datetime.strptime(date_str, "%d-%m-%y")
        except:
            date_obj = datetime.now()

        # Modify EXIF data
        img = self.modify_exif(img, date_obj)

        # Add date watermark
        img = self.add_date_watermark(img, date_str)

        # Save to bytes
        output = io.BytesIO()
        img.save(output, format='JPEG', quality=95)
        output.seek(0)

        return output.getvalue()

    def modify_exif(self, img: Image.Image, date_obj: datetime) -> Image.Image:
        """Modify EXIF metadata with new date"""
        try:
            # Format date for EXIF (YYYY:MM:DD HH:MM:SS)
            exif_date = date_obj.strftime("%Y:%m:%d %H:%M:%S")

            # Try to get existing EXIF data
            exif_dict = None
            if "exif" in img.info:
                exif_dict = piexif.load(img.info["exif"])
            else:
                exif_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}

            # Modify date fields
            exif_dict["0th"][piexif.ImageIFD.DateTime] = exif_date
            exif_dict["Exif"][piexif.ExifIFD.DateTimeOriginal] = exif_date
            exif_dict["Exif"][piexif.ExifIFD.DateTimeDigitized] = exif_date

            # Convert back to bytes
            exif_bytes = piexif.dump(exif_dict)

            # Create new image with modified EXIF
            output = io.BytesIO()
            img.save(output, format='JPEG', exif=exif_bytes, quality=95)
            output.seek(0)

            return Image.open(output)

        except Exception as e:
            print(f"Error modifying EXIF: {e}")
            return img

    def add_date_watermark(self, img: Image.Image, date_str: str) -> Image.Image:
        """Add date watermark to top-right corner of image"""
        # Create a copy to draw on
        img_with_watermark = img.copy()
        draw = ImageDraw.Draw(img_with_watermark)

        # Calculate font size based on image width (2% of width)
        font_size = max(int(img.width * 0.02), 20)

        # Try to use a nice font, fall back to default if not available
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", font_size)
        except:
            try:
                font = ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", font_size)
            except:
                font = ImageFont.load_default()

        # Get text bounding box
        bbox = draw.textbbox((0, 0), date_str, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]

        # Position at top-right with some padding
        padding = int(img.width * 0.01)
        x = img.width - text_width - padding
        y = padding

        # Draw background rectangle for better visibility
        bg_padding = 5
        draw.rectangle(
            [x - bg_padding, y - bg_padding, x + text_width + bg_padding, y + text_height + bg_padding],
            fill=(0, 0, 0, 180)
        )

        # Draw text in white
        draw.text((x, y), date_str, fill=(255, 255, 255), font=font)

        return img_with_watermark

    def set_file_timestamps(self, file_path: str, date_obj: datetime):
        """Set file created and modified timestamps"""
        timestamp = date_obj.timestamp()
        os.utime(file_path, (timestamp, timestamp))