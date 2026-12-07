# T630 · Checkpoint C32–C34

Aggiornamento tecnico del 7 dicembre 2026 per Daphile Next Audio, fw2612050895. Questa è una raccolta di sorgenti e risultati, non una release ISO.

## Stato verificato

- **DaphileCamillaDSP 0.4.96** è installata sullo SSD del t630 testato. SHA-256 pacchetto `225b1cebbde9997b034ef5bd9f66339c31d70cf247f783d1912c37ae12946aa2`.
- Motore basato su `883a615e1e93269acb7f9ae3b2700c0433fd35f9` con correzione della fine del flusso ALSA. PCM RME chiuso in STOP con player LMS acceso, riapertura protetta al PLAY.
- A 44,1 kHz i primi 176.400 e gli ultimi 352.800 frame confrontati erano bit-identici all'USB e non si sono osservati XRUN.
- IRQ xHCI fisso sul core 1 con OpenRC e T2 sui core audio 2–3. Non applicati il profilo scheduler storico, C2 OFF o FIFO 11 sul feeder.
- La serie di ripetizione C34 ha dato **109/107/24 µs** di p99 wake-to-run aggregato senza cambiare configurazione. Il p99 di AlsaPlayback era 13/12/6 µs. Non è una misura del DAC e i precedenti 18–21 µs non identificano un profilo ripetibile.

## Materiale pubblicato

- `patches/` conserva la catena applicativa C27/C29/C30/C31/C32 e la correzione ALSA C24. Le patch sono differenziali, non vanno applicate tutte insieme a una base diversa.
- `scheduler/` conserva il sorgente della politica xHCI qualificata e degli osservatori per il banco. Gli osservatori richiedono i prerequisiti del banco nativo e non sono una procedura automatica di installazione.
- `metrics.json` contiene solo misure numeriche, stato e hash di provenienza. Audio grezzo, dati della coda, copie di recupero e inventario operativo restano privati.

La candidata ISO R4b include T2 e 0.4.92, non 0.4.96 e non la nuova politica IRQ. R5 0.4.93 non qualificata sul fisico. Rimangono aperti la robustezza di alcuni ritorni in STOP, T02/R22 e la nuova matrice multirate/DSD. Nessun aggiornamento del firmware RME eseguito.
