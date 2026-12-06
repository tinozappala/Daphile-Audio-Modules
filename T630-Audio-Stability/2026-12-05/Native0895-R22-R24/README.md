# Native0895 R22/r24

R22 e la guardia r24 sono attivi su MATTEO. Il preflight operativo è passato e la ISO privata Native0895 è stata composta e riletta integralmente.

La ISO ha avviato Daphile in QEMU BIOS/KVM. La prova VM con rollback congiunto BOOT/DATA ha completato la sequenza 0893 → 0895 → 0893 con tre spegnimenti normali e confronto byte per byte del ripristino.

Il boot UEFI è stato verificato in QEMU/KVM. La pagina informativa del guest ha risposto HTTP 200 dichiarando la versione 26.12-b050895-x86_64-rt. La VM era collegata a una rete QEMU isolata, con inoltro limitato al loopback. La schermata della console è rimasta su TianoCore anche dopo il passaggio a tty2 e la visualizzazione resta da diagnosticare.

La prima prova consultava la radice HTTP e non riconosceva il reindirizzamento. L'osservatore corretto verifica direttamente la pagina informativa e la versione del guest. La ISO originale è rimasta invariata.

I sorgenti completi, le ricevute operative e la policy specifica dell'host sono conservati negli archivi privati del progetto. La pubblicazione dei sorgenti nel repository pubblico rimane sospesa dopo la revisione automatica.

## Collaudo fisico

Native0895 è stato installato e avviato sul t630. Il collaudo ha completato 60 finestre con brani reali, coprendo PCM 44,1–352,8 kHz e DSD64/128/256. La prova HDO temporanea ha completato A/B/A con ripristino verificato. Il motore ha segnalato incrementi del contatore di clipping in sei finestre ON. I dati e le condizioni di confronto sono conservati nel rapporto privato del progetto.

## Primo ciclo di consolidamento del Master Plan

| Verifica | Esito | Limite |
| --- | --- | --- |
| Recupero della .0895 | Copia coerente BOOT/DATA e rilettura integrale del clone USB, SHA-256 coincidente sull'intera estensione sorgente | Nessun avvio headless del clone confermato sul t630. Non è un ripristino fisico qualificato. |
| PCM nativo a 44,1 kHz | 103.296 frame stereo di una finestra USB OUT archiviata coincidono bit per bit con la decodifica indipendente. Il controllo negativo a un bit non coincide. | Una finestra in bypass digitale. Non include il segnale analogico. |
| CamillaDSP Flat | 1.572.864 campioni PCM allineati e identici su 12 casi file-in/file-out. Sul t630, con il profilo Flat letto dalla GUI, altri 393.216 campioni identici a 44,1 kHz. | Motore eseguito in modalità file, ALSA e DAC esclusi. La commutazione ON/OFF reale e l'ascolto controllato restano aperti. |
| REW PEQ | Riprodotta la perdita silenziosa di gain su LPQ/HPQ/NO. La correzione rifiuta questi ingressi e mantiene valido il flusso GUI → API → motore per i casi validi. | Correzione collaudata su una copia di laboratorio, non installata sul player. |
| FIR | Convoluzione stereo verificata in laboratorio a 44,1, 48, 96 e 192 kHz e sul t630 in modalità file a 44,1 kHz. | La prova file non qualifica i margini real-time o il rollback della catena audio nativa. |

Le misure digitali permettono di scartare alcune cause di alterazione dei campioni nel perimetro provato. Non dimostrano un miglioramento udibile. I sorgenti, le configurazioni e le ricevute operative restano nei depositi privati di progetto.
