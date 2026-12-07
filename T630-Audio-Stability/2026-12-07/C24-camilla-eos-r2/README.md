# CamillaDSP sul t630 · Fine flusso ALSA e confronto RME

7 dicembre 2026 · Daphile .0895 · Camilla pacchetto sperimentale 0.4.90

Questa candidata corregge il fine-stream ALSA sul RME ADI-2 DAC FS in PCM stereo S32_LE. Base upstream CamillaDSP next5 a commit 883a615e1e93269acb7f9ae3b2700c0433fd35f9, Cargo.lock 243e3a28b13aa38620a8ba5f698853c6c31981dd70b2b1cd74f8df9f8876e089, rustc 1.100.1 per x86_64-unknown-linux-gnu. Le modifiche a CamillaDSP seguono le licenze del progetto a monte, GPLv3 oppure MPL 2.0. [Sorgenti e licenze upstream](https://github.com/HEnquist/camilladsp/tree/883a615e1e93269acb7f9ae3b2700c0433fd35f9)

Il motore mantiene aperto il PCM non bloccante fino al completamento del drain, con termine temporale e gestione dell’arresto. Limita la parte valida dell’ultimo blocco dopo il DSP. Sul dispositivo USB verificato, per il formato stereo S32_LE, aggiunge a fine flusso il silenzio necessario a proteggere l’ultimo periodo. I campioni della sorgente sono confrontati sui dati USB OUT inviati e sui completamenti riusciti.

| Prova | Risultato |
|---|---|
| 44,1 kHz, file di 353.147 frame | Lo stock perde 3.963 frame in ciascuno degli otto confronti CPU. La candidata li consegna tutti, inclusa la coda PEQ attesa dal render su file. |
| Confini del blocco a 44,1 kHz | Tre lunghezze con resto 0, 1 e 1.023 su 1.024 passano con Flat e 48 biquad. |
| Quattro coppie CPU per profilo, t630 nativo, uscita RME | Flat +9,78% mediano, intervallo +9,48% … +10,22%. PEQ 24+24 +6,64%, intervallo +5,68% … +7,59%. |
| Quattro frequenze | 3.516.184 frame sorgente totali in 14 riproduzioni della campagna iniziale, tutti identici ai relativi riferimenti, zero XRUN e nessun byte non nullo dopo la sorgente. |
| Percorso applicativo fisico | Due riproduzioni LMS → Squeezelite → loopback → arecord → gate → Camilla → RME. T2 applicato, 441.347 frame per riproduzione, zero XRUN. Pacchetto 0.4.90 temporaneo, controller di prova e player isolato. |
| Avvio dell’ISO, installazione e OpenRC | Daphile Web e LMS 9.0.3 rispondono. Il clone su disco conferma worker 0.4.90 prima e dopo riavvio OpenRC, stessa impronta del motore e buffer 2.048×2. |
| 192 kHz | Il blocco 4.096 elimina l’avviso iniziale del puntatore in 8 prove su 8. La mediana processo → primo completamento USB con PEQ passa da 24,33 a 66,72 ms. Default conservato a 2.048×2. |
| Libreria ALSA | La 1.2.16.1 funziona sul RME anche con Squeezelite nativo. 441.347 frame identici per ciascuno dei sei bracci, CPU senza guadagno ripetibile. La candidata usa 1.2.13. |

La ISO di laboratorio integra il delta LMS #1280 e il modulo 0.4.90, con rollback 0.4.88. L’hash del binario R2 è d786eac3974214c583623168925b64ad1f167d5fb5a15f9161799df789ade464. L’ISO verifica SHA-256 f24d12703fc4048634f5b011d961c18c5bc16dd187af3c5046fd9118858d2819. I test su bus USB misurano il payload digitale lato host. L’effetto acustico, la commutazione Flat/Bypass tramite il broker residente e il rilascio T02/R22 richiedono i rispettivi collaudi.

## Riproduzione

Nel checkout pulito del commit upstream indicato, applicare CamillaDSP-883a615-alsa-eos-r2.patch con git apply. Usare il Cargo.lock con l’impronta sopra riportata e compilare con cargo build --locked --release. Eseguire cargo test --locked --workspace. Il collaudo di questo ciclo registra 364 test Rust passati. qualify_eos.py ricalcola l’ammissione dai risultati grezzi della campagna fisica. test_qualify_eos.py include casi negativi di coda troncata, byte non nulli dopo il PEQ e cattura incompleta. C24_R2_MISURE.json contiene i risultati aggregati pubblicabili.
