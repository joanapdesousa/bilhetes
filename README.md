# Seis bilhetes

Um presente: seis "bilhetes" para cinemas independentes de Lisboa e do Porto.
A app mostra os filmes e as sessões de cada cinema, com cartaz e sinopse.
Quando ele escolhe uma sessão e carrega em "Quero este", abre-se o WhatsApp com a mensagem para a Joana.

## Como funciona

- `robo/atualizar.py` lê os sites dos cinemas e grava `data/sessoes.json`.
- `.github/workflows/atualizar.yml` corre o robô todos os dias às 6h e guarda a programação nova.
- `index.html` é a app; o GitHub Pages publica-a.
- `config.js` tem o número de WhatsApp da Joana.

## Fontes

| Bilhete | Cinema | De onde vêm os dados |
|---|---|---|
| Lisboa I | Cinemateca | cinemateca.pt (página de programação e ciclos) |
| Lisboa II | Cinema Ideal | filmspot.pt (o site do Ideal estava em baixo) |
| Lisboa III | Nimas | medeiafilmes.com |
| Lisboa IV | São Jorge | cinemasaojorge.pt (só sessões de cinema) |
| Porto I | Batalha | batalhacentrodecinema.pt/calendario |
| Porto II | Trindade | cinematrindade.pt |

Para correr à mão: separador **Actions** → **Atualizar programação** → **Run workflow**.
