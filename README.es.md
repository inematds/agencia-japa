# INEMA Traffic AI — agencia de tráfico pagado con freno

[![INEMA Traffic AI](guia/assets/banner-es.jpg)](https://inematds.github.io/agencia-japa/guia/es/)

**🇧🇷 [Português](README.md) · 🇺🇸 [English](README.en.md) · 🇪🇸 [Español](README.es.md)**

## Qué es

**Instalas, en un Docker, una agencia que cuida tus anuncios en Meta y Google, y no sale ni un centavo de más sin tu sí.** El kit trae tres cosas:

- el motor: recoge los números cada 5 minutos, evalúa cada anuncio con reglas fijas y propone el cambio;
- el panel: ves los clientes, apruebas o rechazas cada propuesta y detienes todo con un botón;
- el simulador: un Meta y un Google de mentira, para probar todo sin gastar nada.

Hoy funciona solo en simulación. Conectarlo a las cuentas reales es un paso que das tú, con tus claves, y al principio solo lee.

## 📖 Guía de uso

Guía completa (landing + paso a paso): **https://inematds.github.io/agencia-japa/guia/es/** · Construir desde cero: [PLAYBOOK.md (en portugués)](PLAYBOOK.md)

---


Sistema que gestiona anuncios en **Meta Ads** y en **Google Ads** para varios clientes: recoge las cifras, juzga
cada anuncio con reglas fijas, propone pausar o tocar el presupuesto, pide tu aprobación en el panel y solo entonces ejecuta,
siempre dentro de los límites que tú aprobaste. La IA sugiere; **quien mueve el dinero es código determinístico**.

> **Estado actual (v0.3.0): en construcción, solo en SIMULACIÓN.** Meta y Google son simuladores que imitan las API oficiales.
> No se ha tocado ninguna cuenta real. Lo que falta probar con las claves reales está en
> [`VALIDAR-COM-CHAVES.md`](VALIDAR-COM-CHAVES.md).

## Probar ahora (simulación)

| Dónde | Dirección | Usuario / contraseña |
|---|---|---|
| VPS de prueba | https://japa.inema.club | `admin` / `simulacao123` (todo) · `cliente` / `simulacao123` (solo el SIM-A) |
| Tu máquina | `operacao/demo-local.sh` → http://127.0.0.1:8710 | los mismos |

La contraseña `simulacao123` solo sirve en la simulación: con el modo real activado, el panel rechaza el inicio de sesión con ella.

- **[`SIMULACAO.md`](SIMULACAO.md)**: guía completa de la simulación, con lo que se simula, un recorrido de prueba en el
  panel, cómo ejecutarla en tu máquina o en una VPS, los escenarios de fallo y lo que la simulación demuestra y lo que no.
- **[`TORNAR-REAL.md`](TORNAR-REAL.md)**: cómo pasar a las cuentas reales de Meta y Google, paso a paso.
  Muestra las credenciales, el cliente real, la fase de solo lectura en sombra, la escritura con aprobación y las
  carencias que aún faltan en el código.

## Qué hace

| Motor | Qué hace | Dónde |
|---|---|---|
| Inteligencia | diagnóstico, estrategia y creativos como archivos para aprobación; hecho con fuente, hipótesis marcada | `trafego/ia.py`, `clientes/<id>/conteudo/` |
| Ejecución | adaptadores Meta (Graph API) y Google (REST): el mismo código habla con el simulador y con el real | `trafego/adaptadores/` |
| Optimización | juez con las reglas del kit `meta-ads-com-freio` (72 h sin tocar, corte por costo, fatiga, ganador) | `trafego/juiz.py`, `trafego/freio.py` |
| Control financiero | límites aprobados por hash, exposición en el peor caso, nunca enviar la misma operación dos veces, conciliación leyendo la plataforma, parada general | `trafego/limites.py`, `trafego/executor.py`, `trafego/controle.py` |
| Creación de campañas | la IA escribe la campaña en un archivo; el código la revisa; tú apruebas; se crea **pausada** en Meta o Google | `trafego/criacao.py`, `clientes/<id>/criar/` |
| Panel | ver, aprobar, crear, pedir activar, parar, reanudar, cambiar autonomía; roles admin y cliente | `painel/` |

Los 4 verbos de escritura: **pausar, reducir presupuesto, aumentar hasta 20%, activar**. Desde la v0.3.0 hay una quinta
vía, separada: **crear campaña**, siempre con tu clic y siempre pausada (sección abajo).

## Crear campaña (pausada) — novedad en la v0.3.0, solo en el simulador

Hasta ahora el sistema solo se ocupaba de campañas que ya existían. Ahora también **crea** campañas, con dos aprobaciones tuyas.
Hoy funciona en la simulación de tu computadora (`operacao/demo-local.sh`); en el panel de prueba (japa.inema.club)
llega después de la medición de 48 h en curso, prevista para terminar el 16/12/2026.

1. **La IA escribe la campaña en un archivo** (`clientes/<id>/criar/<nome>.json`): presupuesto por día, público o
   palabras clave, región, anuncios y el enlace. Usa la estrategia y los creativos del cliente. También puedes
   escribir el archivo a mano.
2. **El código verifica, sin IA**: presupuesto dentro del tope por campaña, enlace solo en el dominio del cliente, ninguna frase
   prohibida por la política de anuncios ("cura", "garantido", "antes e depois"…), longitud de títulos y texto.
   Si algo está mal, el panel muestra qué corregir y no permite continuar.
3. **Tú apruebas en el panel** (bloque "Campanhas para criar"). Antes de aprobar, ves los anuncios, el público y la
   cuenta: "si se activa, el peor caso del día queda en R$ X de R$ Y".
4. **Se crea PAUSADA**: campaña, conjunto (Meta) o grupo y palabras clave (Google) y anuncios. La campaña es
   el interruptor general; apagada, no gasta nada. Si la plataforma devuelve la campaña encendida, el sistema la apaga
   de inmediato y envía una alerta crítica.
5. **Para encenderla, segundo clic**: en la tabla de campañas, "pedir para ativar". La solicitud pasa por el tope del día y
   de la plataforma y espera tu "Aprovar", como cualquier aumento de gasto.

Lo que protege la creación:

- **Nunca duplica.** Cada pieza lleva una referencia en el nombre (`[ij:3f9a1c20]`). Si la plataforma no responde, el
  sistema lee la cuenta antes de volver a intentar y reutiliza lo que ya existe.
- **Una falla a mitad de camino no enciende nada.** La solicitud queda "parcial", todo pausado, y el botón "Continuar criação" la termina
  sin repetir piezas.
- **El botón Parar también vale aquí**: se verifica antes de cada pieza.
- **Máximo 2 creaciones por día por cliente** (`criacoes_por_dia` en `limites.json`), y cada una cuenta como una
  escritura del día.
- **Credencial sin permiso** de creación: la solicitud se detiene y la autonomía del cliente baja a AL3.

Probado en el simulador (10 escenarios, `python3 -m trafego e2e --cenarios criacao`): creación completa en las dos
plataformas, respuesta perdida sin duplicar, falla a mitad de camino y reanudación, campaña que nace encendida, anuncio
rechazado en la revisión, Parar antes y a mitad de camino, dos ejecutores al mismo tiempo, tope, falta de permiso y 20 caídas
del proceso en medio de la creación, con 0 duplicadas y 0 campañas encendidas sin aprobación.

**Lo que el simulador no prueba:** la revisión real de los anuncios por Meta y Google, el envío real de imagen y
video, la Página de Facebook e Instagram vinculados, el Pixel, las categorías especiales (crédito, empleo, vivienda)
y el presupuesto mínimo de cada plataforma. En el entorno real, la creación solo entra después del Paso 4 de `TORNAR-REAL.md` (en portugués).

## Niveles de autonomía

| Nivel | Qué ocurre |
|---|---|
| AL3 | solo observa; no se ejecuta nada (descenso automático ante credencial vencida o permiso perdido) |
| SOMBRA | propone y registra lo que habría hecho; evalúa después si habría acertado; no se ejecuta nada |
| AL4 | ejecuta solo lo que un humano aprobó en el panel (código de la operación, validez de 30 min, uso único) |
| AL5 | ejecuta por sí solo los verbos que `limites.json` marca como `al5` (ej.: pausar, reducir); el resto sigue en AL4 |

Subir de nivel: solo un humano, en el panel, escribiendo el nivel y el cliente. Bajar: automático.

## El proceso, de principio a fin

🧠 sesión con Nei · ⚙️ script/timer · 🤖 `claude -p`

| # | Paso | Comando | Quién |
|---|---|---|---|
| 1 | Pruebas locales (unidad, panel, freno) | `python3 -m unittest discover -s testes -t . -v` | ⚙️ |
| 2 | Carga: varias manos disputando el mismo sobre | `python3 testes/carga/duas_maos.py --processos 8 --ops 200` | ⚙️ |
| 3 | De punta a punta acelerado (27 escenarios, 10 de creación + 30 días, 2 clientes) | `python3 -m trafego e2e --dias 30 --cenarios todos --semente 42` | ⚙️ |
| 3b | Ejecutar la simulación en tu máquina (sin Docker) | `operacao/demo-local.sh` | ⚙️ |
| 4 | Desplegar en la VPS (la primera vez siembra clientes simulados y usuarios) | `operacao/instalar.sh --primeira` | 🧠 |
| 5 | Actualizar la VPS | `operacao/instalar.sh` | 🧠 |
| 6 | Operación continua: recolección, juez, ejecución de las aprobadas cada 5 min | servicio `nucleo` del compose (`trafego daemon`) | ⚙️ |
| 7 | Aprobar o rechazar propuestas, parar, reanudar | panel `https://japa.inema.club` | 🧠 |
| 8 | Copia de seguridad cifrada diaria (14 días) | timer `agencia-japa-backup.timer` → `operacao/backup.sh` | ⚙️ |
| 9 | Comprobar la salud | `docker compose -p agencia-japa exec nucleo python3 -m trafego saude --janela 48h` | ⚙️ |
| 10 | Diagnóstico/estrategia/creativos de un cliente (por la suscripción, nunca API) | `TRAFEGO_IA_MOTOR=assinatura python3 -m trafego ia --cliente <id>` | 🤖 |
| 10b | La IA escribe una campaña para aprobar (nada se crea sin tu clic) | `TRAFEGO_IA_MOTOR=assinatura python3 -m trafego ia-campanha --cliente <id> --plataforma meta --slug <nome>` | 🤖 |
| 10c | Aprobar la creación y después pedir activar | panel, bloques "Campañas para crear" y "Campañas" | 🧠 |
| 11 | Cambiar una plataforma a real (después de las claves y de la autorización) | `operacao/modo.sh real meta <cliente> --por <nome>` | 🧠 |

## Línea de comandos

```
python3 -m trafego estado --cliente SIM-A           # modo, trava, campanhas ativas, operações por estado
python3 -m trafego juiz --cliente SIM-A             # vereditos do juiz
python3 -m trafego relatorio --cliente SIM-A        # relatório diário (marca SIMULADO)
python3 -m trafego parar --cliente SIM-A --por nei  # trava + pausa todas as campanhas
python3 -m trafego retomar --cliente SIM-A --por nei --confirmacao "RETOMAR SIM-A"
python3 -m trafego limites --cliente SIM-A --conferir
python3 -m trafego pendencias-reais > VALIDAR-COM-CHAVES.md
python3 -m trafego ia-campanha --cliente SIM-A --plataforma google --slug teste
python3 -m trafego criar --cliente SIM-A --spec serum-meta
python3 -m trafego criacoes --cliente SIM-A
python3 -m trafego aprovar-criacao --cliente SIM-A --criacao 1 --hash <hash> --usuario nei
python3 -m trafego continuar-criacao --cliente SIM-A --criacao 1 --usuario nei
```

Códigos de salida: 0 ok · 2 entrada · 3 bloqueado por regla · 4 parada general · 5 modo (sombra/AL3) · 6 aprobación rechazada.

## Despliegue

- Docker Compose con 3 servicios (`simulador`, `nucleo`, `painel`), límites de memoria (160/256/192 MB),
  contenedores sin privilegios y de solo lectura. Solo el panel publica un puerto, y solo en `127.0.0.1`.
- En simulación, el núcleo y el simulador están en una red **sin salida a internet**: llamar a la API real por error es
  imposible por construcción.
- nginx del host con HTTPS (certbot), firewall con 22/80/443, copia de seguridad cifrada diaria.

## Próximas fases (todo en el simulador primero)

Hoy el sistema **cuida** campañas que ya existen: las lee, pausa lo que gasta mal, reduce y pide tu clic para
aumentar. Todavía **no crea** campañas. El 15/12/2026 Nei aprobó construir el resto, **siempre primero en el
simulador**, con cuentas falsas y dinero ficticio. Plan completo (en portugués):
[`PLANO-SIMULACAO-COMPLETA.md`](PLANO-SIMULACAO-COMPLETA.md).

| Fase | Qué ganas | Estado |
|---|---|---|
| F1 | La IA arma la campaña (presupuesto, público, anuncios, palabras clave); tú apruebas; se crea **pausada** en Meta y Google; después pides "activar" en el panel | **hecha (v0.3.0)**, sección de arriba |
| F4 | Conversiones: página de destino, UTM, Pixel/CAPI simulados, conversión atrasada; informe con ROAS e ingresos | planificada |
| F2 | Google completo: palabras clave, negativas, términos de búsqueda, región y pujas | planificada |
| F3 | Creativos con imagen y video, biblioteca con versiones y el resultado de cada una | planificada |
| F5 | Optimización amplia: mover presupuesto entre campañas, prueba A/B, deshacer lo que empeoró | planificada |
| F6 | Panel y portal completos: alta de cliente, onboarding por formulario, filtros, informe semanal y mensual en PDF | planificada |
| F7 | Inteligencia de mercado: competidores y biblioteca de anuncios, con fuente y fecha | planificada |
| F8 | Documentación completa, credenciales cifradas, prueba con 50 clientes | planificada |

Reglas que no cambian en ninguna fase: crear siempre necesita tu clic y siempre empieza pausado; activar y aumentar
pasan por el tope y por tu clic; el botón Parar vale para todo; los 17 escenarios de prueba de hoy siguen dando el
mismo resultado. Cada fase entra en este README y en la guía cuando se cierra, diciendo también lo que la
simulación no prueba.

## Límites honestos

- El simulador se escribió a partir de la documentación pública, sin ver respuestas reales. Prueba la lógica de este lado,
  no la fidelidad a la plataforma. Primer paso con clave real: grabar respuestas y compararlas con el contrato.
- Pausar no detiene el gasto en el mismo segundo; el gasto reportado se retrasa. El sistema mide el remanente y avisa; no promete
  un tope inviolable.
- Ningún número del informe es una promesa de resultado. Ingreso atribuido ≠ confirmado ≠ beneficio.

## Archivos

`SIMULACAO.md` (guía de la simulación), `TORNAR-REAL.md` (paso a real), `PLANO.md` (plan), `ANALISE.md` (análisis de la solicitud original), `DECISOES.md`, `SEGURANCA.md`, `FALHAS.md`,
`CHANGELOG.md`, `VALIDAR-COM-CHAVES.md`, `CONTINUAR.md` (retomar el trabajo), `simulador/contrato/` (contrato de las API).
