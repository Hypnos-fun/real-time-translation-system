from PIL import Image

def process_logo(input_path, output_path):
    print(f"Processing {input_path} -> {output_path}")
    img = Image.open(input_path).convert("RGBA")
    data = img.getdata()
    
    new_data = []
    # Base color: #7c5cfc (124, 92, 252)
    # Target color: #00f0ff (0, 240, 255)
    
    width, height = img.size
    
    for y in range(height):
        for x in range(width):
            r, g, b, a = data[y * width + x]
            
            # Grayscale luminosity
            luma = int(0.299 * r + 0.587 * g + 0.114 * b)
            
            # If it's mostly black, make it transparent
            if luma < 20:
                new_data.append((0, 0, 0, 0))
            else:
                # Calculate gradient based on x and y position (top-left to bottom-right)
                progress = (x / width + y / height) / 2
                
                tr = int(124 + (0 - 124) * progress)
                tg = int(92 + (240 - 92) * progress)
                tb = int(252 + (255 - 252) * progress)
                
                # Use luma as alpha for smooth anti-aliased edges
                alpha = int(min(255, max(0, (luma - 20) * (255 / (255 - 20)))))
                new_data.append((tr, tg, tb, alpha))
                
    img.putdata(new_data)
    img.save(output_path, "PNG")
    print(f"Saved transparent logo to {output_path}")

process_logo(r"C:\Users\24241\.gemini\antigravity\brain\415eafb8-6c00-4470-9319-7165a413c5e0\translation_logo_mask_1772176135774.png", r"c:\Users\24241\Desktop\translate\assets\logo_transparent.png")
