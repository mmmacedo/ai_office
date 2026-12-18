# Prompts dos Assets (ComfyUI)

Receita usada nos arquivos de `static/assets/`. Para refazer um desenho, gere com o mesmo modelo e troque a seed ou a descrição.

- **Modelo:** `z_image_turbo_bf16` + `qwen_3_4b` (CLIPLoader tipo `lumina2`) + VAE `ae`
- **Amostragem:** 8 passos, CFG 1, `res_multistep` / `simple`, `ModelSamplingAuraFlow` shift 3, negativo zerado
- **Tamanho:** 1024×1024 (personagens e móveis), 832×1216 (`rack`), 1216×832 (salas)
- **Recorte:** `RemoveBackground` com `birefnet` + `InvertMask` + `JoinImageWithAlpha`; depois cortar as bordas vazias
- **Salas:** cortar a moldura branca e salvar em JPG

O prompt final é **estilo + descrição + sufixo do tipo**.

## Estilo (todos)
> Handmade construction paper cutout collage illustration, flat 2D stop-motion cartoon style, visible paper grain, slightly uneven scissor-cut edges, layered paper with tiny drop shadows, thick black outlines, flat saturated colors, simple bold shapes.

## Sufixos
- **Personagem:** `Full body from head to feet, front view, standing, arms close to the body, oversized round head, big round white eyes with small black pupils, short stubby body, original character, centered, alone, plain solid light gray background, nothing else in the frame, no text.`
- **Móvel:** `Single object, straight front view, centered, plain solid light gray background, nothing else in the frame, no text.`
- **Sala:** `Interior seen straight from the front like a puppet theater stage, flat back wall filling the upper two thirds and flat floor strip in the lower third, large empty middle area, nobody, no people, no desk, no text, no letters.`

## Descrições

| Arquivo | Seed | Descrição |
|---|---|---|
| `agent_claude.png` | 22 | A cute nerdy software developer with messy dark brown hair, large round glasses and a purple hoodie, holding a small tablet. |
| `agent_comfy.png` | 22 | A cheerful digital painter wearing a red beret and a sky-blue smock with paint splatters, holding a paintbrush. |
| `agent_ollama.png` | 11 | A cute friendly white llama mascot standing upright like a person, long ears, fluffy white wool body, wearing big black headphones. |
| `agent_llama.png` | 22 | A cute rebellious brown llama mascot standing upright like a person, long ears, wearing a red t-shirt and a black bandana headband. |
| `agent_docker.png` | 22 | A friendly warehouse dock worker wearing a yellow hard hat and an orange safety vest, holding a clipboard. |
| `desk.png` | 33 | A wide simple brown wooden office desk with two drawers, empty desktop, nothing on top. |
| `rack.png` | 11 | A tall narrow dark navy blue computer server rack cabinet with horizontal server units. |
| `couch.png` | 22 | A wide three-seat purple sofa with round armrests. |
| `coffee.png` | 33 | A red office coffee machine with a white mug under the spout, standing on a small cabinet. |
| `mug.png` | 11 | A small white coffee mug with two little curls of steam. |
| `room_war.jpg` | 33 | Sky-blue office room wall with a small window on the left and a potted plant in the far right corner, dark blue floor. |
| `room_studio.jpg` | 11 | Purple art studio wall with small paint splatters and a hanging string of tiny colorful paper flags along the top, darker purple wooden floor. |
| `room_servers.jpg` | 22 | Dark slate blue server room wall with thin colorful network cables running along the top and a small air vent, dark grey tiled floor. |
| `room_dock.jpg` | 33 | Harbor loading dock, light blue sky with two paper clouds, calm blue sea strip, a small yellow crane on the far right, grey concrete pier floor with yellow stripes. |
| `room_break.jpg` | 33 | Mustard yellow break room wall with a small shelf of mugs at the top right, warm orange floor. |
