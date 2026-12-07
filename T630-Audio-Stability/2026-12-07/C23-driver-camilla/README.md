# T630 .0895 · Verifica di driver e CamillaDSP
7 dicembre 2026

Il motore nativo 5.0.0-beta.2 (1ea8b9c) coincide per SHA-256 con l’eseguibile Linux AMD64 della release ufficiale. La più recente versione finale è 4.1.3. Il ramo di sviluppo next5 è avanti di 68 commit al 3 dicembre e la build 883a615 conserva la stessa versione nominale beta.2. I due eseguibili sono identificati separatamente.

## Confronto offline

Stesso file sintetico a 44,1 kHz, stereo S32_LE, 3.704.400 frame, chunksize 1.024. Sei coppie per sessione e per profilo, ordini AB e BA alternati. Il Flat viene dal compilatore del profilo applicativo. Il PEQ sintetico ha 24 biquad per canale. La metrica è la variazione appaiata del tempo CPU totale del render rispetto alla beta pubblicata.

| Sessione | Guadagno mediano Flat | Guadagno mediano PEQ |
|---|---:|---:|
| Nodo di laboratorio, WSL | 36,49% | 2,96% |
| Stesso nodo con loader e librerie .0895 verificati | 44,33% | 2,99% |

Il Flat supera l’1% in 12 coppie su 12, il PEQ in 9 su 12. Tutti gli output di A e B coincidono per il relativo profilo. Il Flat coincide anche con la sorgente. Nessun dispositivo audio era aperto dal benchmark. Restano da qualificare la latenza durante PLAY, i cambi brano e l’ultimo periodo PCM sul target. Il caso ALSA di fine-stream è ancora aperto a monte. [Workflow dell’artefatto](https://github.com/HEnquist/camilladsp/actions/runs/47073214875) · [Issue 587](https://github.com/HEnquist/camilladsp/issues/587)

## Componenti hardware

La modifica Linux 6.12.119 al ciclo di vita delle richieste di latenza del core PCM è candidata per una prova separata su apertura, arresto e riapertura dello stream. La libasound 1.2.16.1 ha superato la precedente prova temporizzata di Squeezelite in clone, con 974.610 frame coincidenti. Il file firmware della NIC 8168h in uso coincide con quello distribuito da linux-firmware. Nessun nuovo default hardware o DSP è stato applicato all’ISO.
