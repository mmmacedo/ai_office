# Prompts para Geração de Assets no ComfyUI

Use seu workflow padrão (SDXL ou Flux) + nó de remoção de fundo (`RMBG` / `Inspyrenet`) para os personagens.

## 1. Cenário Principal (`background.png` - Proporção 16:9)
> **Prompt:** `2D flat vector illustration, South Park cartoon style, top-down cutaway office floor plan divided into 5 distinct areas: a coding room with dual monitors, an art studio with easel, a server room with server racks, a small loading dock with miniature shipping containers, and a break room with coffee machine and sofa. Construction paper cutout texture, bold black outlines, vibrant flat colors, clean architectural layout, no characters.`

## 2. Personagens (`agent_*.png` - Proporção 1:1, fundo sólido para recorte)
- **Claude Code:**
  > `2D cartoon character illustration, South Park construction paper cutout style, cute nerd developer wearing glasses and a hoodie, holding a glowing terminal tablet, bold black outlines, flat colors, full body, centered on solid white background.`
- **ComfyUI (Artista):**
  > `2D cartoon character illustration, South Park construction paper cutout style, creative digital artist wearing a beret and paint-splattered apron, holding a stylus pen, bold black outlines, flat colors, full body, centered on solid white background.`
- **Ollama / llama.cpp (Engenheiro de Servidores):**
  > `2D cartoon character illustration, South Park construction paper cutout style, sysadmin character wearing headphones and holding a server cable, bold black outlines, flat colors, full body, centered on solid white background.`
- **Docker (Operador da Doca):**
  > `2D cartoon character illustration, South Park construction paper cutout style, warehouse worker wearing a yellow hard hat and safety vest, holding a clipboard next to a tiny blue shipping container, bold black outlines, flat colors, full body, centered on solid white background.`

