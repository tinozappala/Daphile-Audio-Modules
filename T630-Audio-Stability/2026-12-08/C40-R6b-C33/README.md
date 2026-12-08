# C40 — Avvio C33, USB e diagnostica a 44,1 kHz

8 dicembre 2026. HP t630 con RME ADI-2 DAC FS, firmware fw2612050895, kernel 6.12.117 RT, T2 sui core 2–3 e CamillaDSP 0.4.97 con motore 883a615 ed EOS fix.

## Stato e risultati

- Sul sistema SSD il servizio C33 è attivo: IRQ xHCI del RME richiesto ed effettivo sul core 1. Il PCM resta chiuso in STOP con player acceso. La coda, il profilo e i controlli RME sono stati ripristinati.
- Dopo un reboot precedente, la migrazione IRQ poteva non essere confermata se il controller non produceva interrupt. Una lettura dei descrittori USB, controllata e limitata al solo PCM chiuso, ha prodotto gli interrupt necessari. Il candidato ha superato sei test automatici e un pilota fisico reversibile, ed è stato installato nel servizio persistente con backup verificato. Il reboot completo dopo questa installazione è ancora da verificare.
- In tre finestre finali su SSD a 44,1 kHz, dopo l'installazione: CPU 6,834/7,008/6,879% in STOP e 9,659/9,157/9,291% in PLAY. IRQ zero in STOP e tutti sul core 1 in PLAY; nessuno XRUN né perdita di trace. P99 aggregato risveglio→esecuzione 85/33/108 µs; FileCapture 13/13/12 µs, feeder 109/109/109 µs. Sono latenze di scheduling, non latenza del DAC. Il p99 aggregato basso non è stabile.
- La R6b-LAB è stata avviata sul t630 da USB senza installarla sull'SSD. C33 di fabbrica si è attivata automaticamente. La R6b non include il successivo fix persistente C33 descritto sopra.
- Nella R6b è emerso un problema di configurazione iniziale: con le impostazioni del player solo implicite nei default nativi, la riapertura PCM dopo STOP viene rifiutata. Esplicitando temporaneamente gli stessi valori nella sessione live, la cattura ha verificato bit-identici 176.400 frame iniziali e 352.800 finali a 44,1 kHz, senza XRUN e senza perdite USB. La configurazione temporanea è stata successivamente ripristinata. La R6b resta LAB e non è qualificata per la promozione senza correzione e nuovo collaudo.
- Un candidato per riconoscere i default espliciti del sistema mantenendo i controlli sulle frequenze ha superato venti test automatici, ma non è ancora installato né qualificato fisicamente. Il sistema SSD corrente contiene già le due impostazioni esplicite richieste.

ISO R6b-LAB SHA-256 `309a741cddb7827decd0599a44715451e1ba5a46b2de4c2af48567901928ba56`. Rootfs SHA-256 `622b4cc88b451dd4989b804120532ae332f660795e7c07e16d5708879219b7f2`.

I file di questa cartella sono sorgenti e candidati documentati, non una release definitiva. Prima di distribuirli completare verifica della persistenza al reboot, integrazione nell'immagine, misure comparative e collaudo end-to-end.

Tino Zappala, Milano — 2026
