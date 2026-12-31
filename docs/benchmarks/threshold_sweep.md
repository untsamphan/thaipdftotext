# Outline Verification Threshold Sweep

- **Model**: `model_tier12_k3_int8.bin` (`Tier1+2_All_203f`)
- **Fonts (4)**: `Ayuthaya.ttf`, `Krungthep.ttf`, `Sathu.ttf`, `Silom.ttf`
- **Glyphs**: `348` Thai (`U+0E01–U+0E5B`), `372` ASCII (`U+0021–U+007E`)
- **Defaults**: `tau_sim=0.76`, `min_prob=0.55`, `min_margin=0.15`, `min_consensus=0.8`

## 1. `tau_sim` Sweep (`min_prob=0.55`, `min_margin=0.15`)

| `tau_sim` | Thai Coverage | Accepted Top-1 | False-Accept Err | ASCII→Thai Leaks |
|---|---:|---:|---:|---:|
| `0.70` | 85.6% | 98.99% | 0.86% | 1 (0.27%) |
| `0.72` | 85.6% | 98.99% | 0.86% | 1 (0.27%) |
| `0.74` | 85.6% | 98.99% | 0.86% | 1 (0.27%) |
| `0.76` *(default)* | 85.6% | 98.99% | 0.86% | 1 (0.27%) |
| `0.78` | 85.6% | 98.99% | 0.86% | 1 (0.27%) |
| `0.80` | 85.1% | 99.32% | 0.57% | 1 (0.27%) |
| `0.82` | 84.5% | 99.32% | 0.57% | 1 (0.27%) |

## 2. `min_prob` Sweep (`tau_sim=0.76`, `min_margin=0.15`)

| `min_prob` | Thai Coverage | Accepted Top-1 | False-Accept Err | ASCII→Thai Leaks |
|---|---:|---:|---:|---:|
| `0.40` | 98.6% | 99.13% | 0.86% | 6 (1.61%) |
| `0.45` | 97.7% | 99.12% | 0.86% | 5 (1.34%) |
| `0.50` | 96.8% | 99.11% | 0.86% | 1 (0.27%) |
| `0.55` *(default)* | 85.6% | 98.99% | 0.86% | 1 (0.27%) |
| `0.60` | 63.8% | 99.55% | 0.29% | 0 (0.00%) |
| `0.65` | 44.0% | 99.35% | 0.29% | 0 (0.00%) |

## 3. `min_margin` Sweep (`tau_sim=0.76`, `min_prob=0.55`)

| `min_margin` | Thai Coverage | Accepted Top-1 | False-Accept Err | ASCII→Thai Leaks |
|---|---:|---:|---:|---:|
| `0.05` | 85.6% | 98.99% | 0.86% | 1 (0.27%) |
| `0.10` | 85.6% | 98.99% | 0.86% | 1 (0.27%) |
| `0.15` *(default)* | 85.6% | 98.99% | 0.86% | 1 (0.27%) |
| `0.20` | 85.6% | 98.99% | 0.86% | 1 (0.27%) |
| `0.25` | 85.6% | 98.99% | 0.86% | 1 (0.27%) |

## 4. Normal ASCII Digit False-Trigger Check (`tau_sim=0.76`, `min_prob=0.55`)

| Font | ASCII digits | Classified as Thai `๐–๙` | Ratio |
|---|---:|---:|---:|
| `Ayuthaya.ttf` | 10 | 0 | 0.00 |
| `Krungthep.ttf` | 10 | 0 | 0.00 |
| `Sathu.ttf` | 10 | 0 | 0.00 |
| `Silom.ttf` | 10 | 0 | 0.00 |
