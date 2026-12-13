# Daphile t630 · C154 · 13 dicembre 2026

Edizione definitiva per il ripristino del profilo t630 con RME. Deriva dalla C152 e integra la regola USB C153 e il relativo controllo del servizio OpenRC. Conserva il kernel 6.12.117-rt23, initrd, LMS 9.0.3 con FullTextSearch C146, chiusura PCM C150, RME 0.5.28 e CamillaDSP 0.4.124-LAB. Il ritardo DoP di 100 ms è specifico del profilo RME e resta separato dalla ISO.

| Verifica | Esito |
|---|---|
| Immagine | Daphile-fw2612130725-C154-6.12.117-rt23-t630-RME.iso |
| SHA-256 | `64fb1b2454a30951bf6000c8bd5ea90a1707a24f5adde2d68df64e3dc176df32` |
| Dimensione | 886308864 byte |
| Rilettura | 32290 elementi coincidenti, 7 percorsi variati rispetto alla C152 |
| USB | 14 test simulati riusciti sui file estratti e sulle patch riapplicate |
| Boot virtuale | BIOS e UEFI, 12 RPC LMS per avvio, player connesso, risposte delle pagine RME e Camilla |
| Prova fisica | C153 sul t630 con base C142 aggiornata, verificata dopo reboot. C154 completa provata solo nelle VM. |

## Regola USB

La presa del DAC sul controller xHCI conserva i due canali. Sulle posizioni 2 e 3 sono bloccati SuperSpeed e Hi-Speed, con verifica dei collegamenti reciproci nel kernel. Resta bloccato SuperSpeed 4. Il canale Hi-Speed 4 senza abbinamento confermato e le USB 2.0 indipendenti rimangono abilitati. La regola opera in Linux, dopo l'enumerazione iniziale. Non garantisce lo spegnimento dei 5 V. Se il DAC o la topologia non corrispondono, oppure se un volume è montato, controllare lo stato di applicazione del servizio. Per avviare un supporto esterno scegliere una presa USB 2.0 indipendente.

## Verifica su copie offline

Le due patch si applicano dalla radice estratta della C152, con `git apply --check` e poi `git apply`. Conservare i file di partenza e verificare entrambe le impronte di destinazione in verified154.json. Copiare test153.py nella cartella dei due script aggiornati e usare `python3 -BI test153.py` su Linux. Non eseguire il test sulla radice di un sistema in uso.

La ricetta build154.py richiede una nuova directory di lavoro, il collegamento seed alla sorgente di avvio del progetto, gli strumenti e la base verificati in ../c152 e i tre file in inputs (i due script aggiornati e test153.py). Il manifesto di verifica identifica gli ingressi. I pacchetti binari, la base proprietaria e i dati individuali restano fuori dal repository pubblico.

Per ricostruire la ISO privata, riunire i nove file numerati, ISO_C154.json e ricostruisci_C154.py. Con Python 3.11 o successivo eseguire `python ricostruisci_C154.py`. Il programma verifica ogni parte, ricontrolla la ISO e preserva un eventuale file già esistente.
