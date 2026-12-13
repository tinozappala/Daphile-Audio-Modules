# Daphile t630 · C186 · 13 dicembre 2026

Edizione definitiva basata sulla C159. Include CamillaDSP 0.4.126-LAB con il confronto A/B di PEQ Studio, RME 0.5.30, la gestione delle porte USB C153, l'indicizzazione LMS C162, la gestione dello scanner C169 aggiornata da C171 e il ripristino della chiusura PCM C173. Kernel 6.12.117-rt23 e initrd invariati.

| Elemento | Valore |
| --- | --- |
| ISO | Daphile-fw2612131600-C186-6.12.117-rt23-t630-RME.iso |
| Firmware | fw2612131600 |
| Dimensione | 890.568.704 byte |
| SHA-256 ISO | `19f0c4f52c8de25ec15ac44c49a77804f420c2c9e69e9baf6cb70d46d74d4008` |
| SHA-256 modulo CamillaDSP | `1dc7b430aa7cedd7f74899e37976b147f3cca795bb43d129cb3593422e7ca827` |
| SHA-256 modulo RME | `2aa68d5d27826931cfd261f65ba0b3de37daef2876fc3493da49fc8c287279ac` |

## Verifiche

- Rilettura del filesystem dalla ISO, 32.300 elementi verificati e 28 percorsi cambiati. Verificati 63 file CamillaDSP e 32 RME. Superati i 14 test simulati della regola USB C153.
- Avvii della ISO in due VM isolate. BIOS e UEFI hanno raggiunto LMS 9.0.3 e il player virtuale. In ogni ambiente 12 risposte RPC su 12, controllo del pannello di confronto e delle impronte JavaScript di CamillaDSP e RME.
- Riavvio fisico del t630 dal sistema SSD già aggiornato, base fw2612121910. Caricamento automatico della versione 0.4.126 con bypass nativo e preset conservato. Codice della GUI coincidente con le due VM. Confermato il ritorno di tutti i setpoint a 1.200.000 kHz dopo la scansione. La nuova ISO non è stata installata o avviata sul dispositivo fisico.

## Utilizzo della GUI

Dal bypass nativo selezionare un preset salvato e avviare il confronto con PCM stereo 44,1 kHz. A conserva l'attenuazione del preset e B aggiunge i filtri. La dissolvenza dura 100 ms. Entrambi i rami modificano i campioni. Per ripristinare il percorso bit-perfect usare STOP e Bypass nativo. Il livello torna a quello originale. La compensazione non agisce nel bypass.

## Verifica delle copie private

Le copie integrali e i sorgenti di questa edizione sono conservati negli archivi privati. Il file ISO_C186.json riporta le impronte delle nove parti da ricomporre in ordine numerico. Il file SHA256SUMS.txt comprende la ISO ricomposta, le parti e gli altri file dell'edizione conservati su Drive.

Per verificare la ISO su Windows eseguire `Get-FileHash -Algorithm SHA256 -LiteralPath 'Daphile-fw2612131600-C186-6.12.117-rt23-t630-RME.iso'` dalla directory che la contiene. Il risultato deve coincidere con l'impronta indicata in tabella.
