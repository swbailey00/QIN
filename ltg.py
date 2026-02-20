from PIL import Image, ImageDraw, ImageFont

def create_qyr_lower_third(name, title, output_path="lower_third.png"):
    # Create a transparent 1920x1080 canvas
    img = Image.new('RGBA', (1920, 1080), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Coordinates for the bar (Bottom Left area)
    # [Left, Top, Right, Bottom]
    bar_coords = [100, 850, 900, 980]
    
    # 1. Draw the "Obsidian" backing (Semi-transparent black)
    draw.rectangle(bar_coords, fill=(10, 10, 15, 200))

    # 2. Draw the "Qyr Accent" (Glowing cyan stripe on the left)
    accent_coords = [100, 850, 115, 980]
    draw.rectangle(accent_coords, fill=(0, 255, 255, 255))

    # 3. Add Text (Requires a .ttf font file in your script folder)
    # For now, we use default; in production, use a tech-style font like 'Orbitron'
    try:
        font_name = ImageFont.truetype("arial.ttf", 50)
        font_title = ImageFont.truetype("arial.ttf", 30)
    except:
        font_name = ImageFont.load_default()
        font_title = ImageFont.load_default()

    draw.text((140, 870), name, font=font_name, fill=(255, 255, 255, 255))
    draw.text((140, 930), title, font=font_title, fill=(0, 255, 255, 255))

    img.save(output_path)
    print(f"Lower Third saved to {output_path}")

# Run it
create_qyr_lower_third("ANCHOR-UNIT 72", "OBSERVATION HUB | SECTOR 4-B")