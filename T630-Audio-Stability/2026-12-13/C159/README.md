# Daphile t630 · C159 · 13 dicembre 2026

Edizione definitiva con RME 0.5.30 e regola USB C153. La base è la C154 con kernel 6.12.117-rt23, initrd invariato, LMS 9.0.3, correzioni C146 e C150 e CamillaDSP 0.4.124-LAB. Il ritardo DoP di 100 ms resta associato al profilo RME.

| Elemento | Riscontro |
| --- | --- |
| ISO | Daphile-fw2612130812-C159-6.12.117-rt23-t630-RME.iso |
| Dimensione | 886.439.936 byte |
| SHA-256 ISO | `42c4fa114ff3702f92eeb51f3cde1c857e8e8464bdc08cc26c4cdc881d8bc5f3` |
| SHA-256 DaphileRME-0.5.30.zip | `2aa68d5d27826931cfd261f65ba0b3de37daef2876fc3493da49fc8c287279ac` |
| SHA-256 studio.js | `848cac6b9bd745d7c3cb8ca3527f2579e59da63d94ebe14e5c92828e4500b237` |

## Modifica e verifiche

Durante la prima lettura del DAC l'interfaccia attende lo stato confermato. Nelle letture automatiche successive mantiene utilizzabile il pannello già caricato. Un comando che incontra una lettura in corso attende fino a 1,8 secondi. Se il riscontro manca o lo stato è incompatibile, la richiesta viene fermata e occorre rileggere il DAC.

- Rilettura della ISO con 32.291 elementi coincidenti, nove percorsi modificati rispetto alla C154 e 32 file del modulo verificati. Superate 14 prove simulate sui componenti USB estratti.
- Due avvii virtuali isolati in modalità BIOS e UEFI. In entrambi rispondono LMS e il player virtuale, con 12 richieste RPC riuscite su 12. Il JavaScript servito dalla GUI RME coincide con quello della versione 0.5.30.
- Sul t630 fisico è stato riavviato il sistema SSD esistente con gli aggiornamenti persistenti. Il modulo 0.5.30 e la regola USB C153 sono stati confermati. I sette pannelli su Line, Phones e IEM sono stati controllati in lettura. L'avviso di attesa è comparso solo alla lettura iniziale nella prova completa. Non è stato eseguito un avvio fisico della ISO C159.

## Riproduzione

Per ricostruire la ISO privata, riunire i nove file numerati, ISO_C159.json e ricostruisci_C159.py. Con Python 3.11 o successivo eseguire `python ricostruisci_C159.py`. Il programma verifica ogni parte, ricontrolla la ISO e preserva un eventuale file già esistente.

La ricetta build159.py richiede una nuova directory di laboratorio isolata con collegamento seed, la base di lavoro verificata in ../c154, i suoi strumenti, inputs/test153.py e il pacchetto DaphileRME-0.5.30.zip. La patch della GUI parte dalla 0.5.28. L'archivio privato conserva i binari e le prove dettagliate. La ISO generica non contiene il profilo personale né il catalogo.

Per riprodurre il modulo, affiancare il pacchetto originale DaphileRME-0.5.28.zip, studio.js.patch e pack_rme.py. Eseguire `python pack_rme.py` con Python 3.13. La procedura verifica le impronte del pacchetto iniziale, dello script e del pacchetto finale prima di salvarlo.
