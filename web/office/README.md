# AGentrix office page

Source of the 3D office that `agentrix office` serves. The built bundle is committed at
`src/agentrix/assets/office/office.js`, so installing AGentrix needs no Node.js.

| File | Purpose |
|---|---|
| `src/main.js` | Renderer, camera, event handling, details panel and controls |
| `src/scene.js` | Office building: floor, glass rooms, desks, lounge, boards, lighting |
| `src/people.js` | Faceless low-poly people: model, walking, sitting, typing, talking |
| `src/layout.js` | Floor plan: spots for each zone and the walking graph |
| `src/demo_transport.js`, `src/demo_entry.js` | In-browser demo run for the standalone preview page |
| `src/boards.js` | Whiteboard (current task) and quality wall (gates and verdicts) drawings |

The page and styles live next to the bundle: `src/agentrix/assets/office/index.html` and `office.css`.

## Rebuild after changing `src/`

```bash
cd web/office
npm install
npm run build
```

`npm run build:demo` also writes `dist/office-demo.html`: the same page with the demo run playing in the browser, no server needed, for sharing a preview.

Try it with `agentrix office --demo`, which plays a scripted run without calling any model.
three.js is MIT licensed; its notice is kept at the end of the bundle.
