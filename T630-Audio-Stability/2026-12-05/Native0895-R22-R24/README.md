# Native0895 R22/r24

R22 e la guardia r24 sono attivi su MATTEO. Il preflight operativo è passato e la ISO privata Native0895 è stata composta e riletta integralmente.

La ISO ha avviato Daphile in QEMU BIOS/KVM. La prova VM con rollback congiunto BOOT/DATA ha completato la sequenza 0893 → 0895 → 0893 con tre spegnimenti normali e confronto byte per byte del ripristino.

Il boot UEFI è stato verificato in QEMU/KVM. La pagina informativa del guest ha risposto HTTP 200 dichiarando la versione 26.12-b050895-x86_64-rt. La VM era collegata a una rete QEMU isolata, con inoltro limitato al loopback. La schermata della console è rimasta su TianoCore anche dopo il passaggio a tty2 e la visualizzazione resta da diagnosticare.

La prima prova consultava la radice HTTP e non riconosceva il reindirizzamento. L'osservatore corretto verifica direttamente la pagina informativa e la versione del guest. La ISO originale è rimasta invariata.

I sorgenti completi, le ricevute operative e la policy specifica dell'host sono conservati negli archivi privati del progetto. La pubblicazione dei sorgenti nel repository pubblico rimane sospesa dopo la revisione automatica.

## Collaudo fisico

Native0895 è stato installato e avviato sul t630. Il collaudo ha completato 60 finestre con brani reali, coprendo PCM 44,1–352,8 kHz e DSD64/128/256. La prova HDO temporanea ha completato A/B/A con ripristino verificato. Il motore ha segnalato incrementi del contatore di clipping in sei finestre ON. I dati e le condizioni di confronto sono conservati nel rapporto privato del progetto.
