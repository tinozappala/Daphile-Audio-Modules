# Daphile Next Audio — sorgenti CamillaDSP 0.4.82

Snapshot del 1 dicembre 2026. Progetto di Tino Zappala.

Questa consegna contiene **i 49 membri testuali esatti del modulo 0.4.82**, con documentazione di qualifica e manifest SHA-256. È una snapshot sperimentale dei sorgenti: non è un installer, un'immagine firmware o una nuova dichiarazione di stabilità generale.

L'archivio privato da cui deriva la versione ha SHA-256 `d792103e520f31e14bf2151c6f9d1a5e49027317859dd11d642efe500ae71ce2`. Il programma CamillaDSP e la libreria `pcm-handoff-guard.so` sono esclusi. La snapshot non costituisce un ambiente di compilazione completo delle dipendenze esterne.

## Cosa cambia rispetto alla snapshot 0.4.76

| Area | Implementazione presente nei sorgenti |
| --- | --- |
| Negoziazione PCM | Il disallineamento di frequenza rilevato prima dell'emissione di effetti può entrare nello stato di attesa; un percorso già attivo o parzialmente impegnato continua a fallire in sicurezza. |
| B01, affinità T2 | Identificazione dei processi e dei ruoli della pipeline, controllo della topologia t630, applicazione ai soli task posseduti e ripristino delle identità originali. Attivazione solo tramite marker di policy sperimentale verificato. |
| B02, gate PCM | Percorso I/O diretto selettivo S32_LE a 44,1 e 96 kHz; modalità lazy separata e opzionale a 44,1 kHz. I formati non ammessi mantengono il comportamento originario. |
| B03/B04, worker nativo | Riutilizzo per thread dell'opener soltanto per l'esatta query di stato in sola lettura; eliminazione di un controllo duplicato soltanto nel percorso canonico DSF, conservando il controllo fresco eseguito da `current_source`. |
| Metadati | Versione del modulo aggiornata a 0.4.82. |

Le sei differenze di file rispetto al pacchetto 0.4.76 sono registrate in [SOURCE_DELTA.json](SOURCE_DELTA.json). Gli altri 43 membri testuali sono identici. I sorgenti non comprendono B08, B11, B15, la diagnostica dei ruoli o altre varianti successive.

## Evidenze e limiti

La [qualifica aggregata](docs/QUALIFICATION_082_AGGREGATE.json) conserva i valori derivati dalle ricevute verificate e gli hash delle evidenze di origine, senza esportare log operativi o dati della libreria musicale.

| Verifica | Risultato osservato | Limite |
| --- | --- | --- |
| Worker fisico 0.4.81 → 0.4.82, PCM 44,1 kHz | Utilizzo di un core 14,5778% → 13,0263%, riduzione relativa 10,643%. | Confronto A/B con quattro blocchi adiacenti da cinque secondi per formato; non è il ciclo A/B/A completo. |
| Worker fisico, DSF64 e DSF128 su trasporto DoP | 3,0692% → 1,4502% e 3,1505% → 1,4681% di un core; riduzioni relative 52,749% e 53,400%. | Misure descrittive della configurazione provata; non promessa generalizzata per altri DAC o carichi. |
| Payload USB OUT lato host | Sette finestre: PCM bypass 44,1/48/96/192 kHz e DoP64/128/256; 4.022.241 frame confrontati esattamente, nessun drop riportato. | Non brani interi, uscita analogica, PCM elaborato con EQ o DSD nativo DSD_U. |
| A07, durata PCM96 con PEQ | Tre ore, 1.081 campioni e 162 telemetrie; nessun XRUN nei contatori e tracepoint osservati e nessuna perdita di traccia. | Qualifica limitata a quella finestra e configurazione; non estesa ad altre frequenze, cambi di frequenza, DSF o rollback. |

Il livello A del Master Plan rimane **chiuso con riserva**; le riserve non sono eliminate da questa pubblicazione. B resta in corso; C e D rimangono aperti. Il ritorno fisico a una configurazione precedente richiede un backup fresco verificato e la qualifica del percorso di ripristino, inclusi i dati condivisi: il solo avvio del firmware di fallback non prova il downgrade del modulo.

## Analisi successive, senza modifica della 0.4.82

L'audit osservazionale R6 separa le condizioni di idle, la località L2 e il traffico. Per il gruppo osservato, nelle finestre di traffico normale e nello strato con ultimo stato C2, risveglio/esecuzione nella stessa coppia L2 e migrazione interna alla coppia, il p99 wake-to-run è **31/31 µs sui core 0/1 a 44,1 kHz** (985/1.038 osservazioni), e **32/32 µs a 96 kHz** (1.396/1.492 osservazioni). Restano code estreme su core già attivi e senza migrazione osservata. Il risultato non dimostra causalità della località L2, non misura il costo hardware di C2 e non giustifica un'affinità permanente al core 1. Le celle con attraversamento L2 non hanno un confronto sufficientemente popolato su entrambi i core.

Il candidato B15, che prova a evitare un'acquisizione annidata di `RLock`, **non è promosso**. La fixture di semantica copre 44 confronti definiti, ma non qualifica l'intero worker o l'hardware. Lo screen di prestazioni su Windows usa un timer CPU quantizzato e non ha mostrato un beneficio convincente; non è una misura di regressione sul sistema Linux. Non è incluso nei sorgenti 0.4.82.

## Integrità e uso

Eseguire `python3 tools/verify_snapshot.py` dalla cartella estratta. Il verificatore legge soltanto i file della snapshot e controlla percorsi, insieme dei file, dimensioni, SHA-256, leggibilità UTF-8 e corrispondenza delle sei versioni esatte. Non importa né esegue il codice audio e non installa nulla.

`MANIFEST.json` elenca tutti i file di contenuto; `SHA256SUMS` copre anche il manifest. I file sotto `source/` conservano integralmente i byte originari, comprese terminazioni di riga e assenza di newline finale dove presenti. Gli avvisi aggiuntivi sono esterni all'albero esatto.

## Licenze

Il codice originale del progetto segue la [licenza MIT di Tino Zappala](LICENSE). I componenti e gli avvisi di terzi mantengono le proprie condizioni, descritte in [THIRD_PARTY.md](THIRD_PARTY.md). L'avviso CamillaEQ già presente nel repository è incluso separatamente in `licenses/`, senza alterare la snapshot. Nessun firmware di base, eseguibile o libreria binaria è distribuito in questa consegna.

La pubblicazione conserva le edizioni precedenti. Questa cartella documenta la versione 0.4.82 e non sostituisce retroattivamente la qualifica della 0.4.76.
