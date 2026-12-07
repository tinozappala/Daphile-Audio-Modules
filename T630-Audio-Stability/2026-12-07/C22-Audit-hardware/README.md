# Audit hardware HP t630 su Daphile .0895

7 dicembre 2026. Revisione dei confronti C09–C21, due letture in STOP sul target e ricalcolo offline delle catture verificate C19. La revisione non modifica firmware, configurazione, ISO o stato del rilascio.

| Riscontro | Decisione |
|---|---|
| T2 sui core 2–3 contro affinità 0–3, a 44,1 kHz. P99 scheduler dei quattro ruoli 41/116/44 µs. L2 condivisa per le coppie 0–1 e 2–3. | Conservare T2 sperimentale, già ereditato nella candidata. Una triade fisica e sezioni contigue di un brano lasciano aperta la replica indipendente. |
| A 1,4 GHz tempo CPU dei quattro ruoli nativi inferiore del 7,55–8,20% in tre serie. In una serie il p99 passa da 51 a 109 e poi 53 µs. | Per l’ascolto mantenere il riferimento 1,2 GHz. Il guadagno offline del workload DSP è separato. |
| Il DAC usa xHCI MSI-X su CPU 2. Il backup usa EHCI su CPU 1. Il PCM resta aperto con LMS in STOP. | Misurare il costo dello stream mantenuto aperto e la latenza del primo PLAY. Identificare i vettori dalle azioni effettive a ogni boot. |
| Il controller audio onboard è rimasto D0 nei cinque controlli effettuati durante 24 s di unbind. | L’esclusione logica è replicabile. Watt e alimentazione fisica delle porte USB richiedono misure dedicate. |
| Nel controllo A0/A1 alla stessa frequenza, 49/882.000 frame differiscono. Tutti gli scarti valgono ±1 unità S32, su un solo canale per frame. Un solo campione diverge confrontando i 24 bit superiori e zero confrontando i 16 superiori. | Controllo bit-exact a 32 bit fallito. Localizzare il primo punto di divergenza con riferimento deterministico. Nessuna attribuzione di causalità o udibilità. |

Le prossime priorità sono il riferimento nativo e il costo dell’osservatore, il confronto di T2 sugli stessi frame, i carichi NAS/SSD/RAM, il comportamento USB in STOP e PLAY e la trasparenza Bypass/Flat. FIFO, segregazione LMS/log, disattivazione C2 e nuove librerie richiedono risultati pertinenti sul target prima della promozione. C15 introduce il solo backport LMS #1280 nel filesystem di base. T02 nativo e rilascio R22 restano aperti.
