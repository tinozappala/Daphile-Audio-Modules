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

## Secondo ciclo — recupero, integrità DSD e baseline hardware

- Su tre DSF reali (DSD64/128/256) due implementazioni di lettura sul t630 coincidono su 65.536 bit per canale per file. Il comparatore DoP/DSD ha inoltre superato 120 combinazioni sintetiche e una prova d'integrazione con l'estrattore USBMON. Nessun nuovo stream DSD è stato catturato all'uscita USB.
- Due diagnosi della copia di recupero in VM isolata osservano esecuzione oltre la prima schermata UEFI e traffico ARP. Non confermano il servizio HTTP o il recupero sul t630 fisico.
- Nelle tre finestre a riposo i due controller audio onboard restano attivi e non incrementano i rispettivi contatori IRQ. La prova non misura consumi, rumore analogico o effetti di una disattivazione.

Il t630 non è stato riavviato. Firmware, DSP e periferiche sono rimasti invariati.

## Terzo ciclo — recupero e CamillaDSP Flat tramite ALSA virtuale

- La rilettura della chiavetta di recupero ha rilevato differenze rispetto all’archivio verificato. Il supporto non è stato usato per avviare il t630. Su una copia virtuale separata è stato ricostruito e riletto l’intero intervallo sorgente, con SHA-256 uguale all’archivio.
- In VM KVM la copia esatta ha superato la consegna UEFI e ha prodotto traffico dal guest. Anche provando un inoltro isolato verso l’indirizzo appreso dal guest, la pagina informativa non ha risposto. La diagnosi seriale separata ha identificato il kernel Native0895. Il restore fisico non è qualificato.
- La catena con gate PCM e ALSA virtuale ha conservato 786.432 valori PCM su 12 casi con quattro frequenze e tre formati d’ingresso. Sul t630 ha conservato anche 65.536 valori PCM di un riferimento reale archiviato. La prova non ha pilotato il DAC né misurato la commutazione ON/OFF o l’udibilità.

## Quarto ciclo — supporto fisico, import REW e porte USB

- Il supporto di recupero è stato rigenerato dall’immagine verificata. Dopo aver corretto la modifica introdotta nel volume EFI al primo reinserimento e applicato la sola lettura al supporto su WIN, un reinserimento distinto ha conservato tutti i 32.017.047.552 byte dell’immagine. Non è stato eseguito un avvio fisico del t630.
- Il candidato CamillaDSP 0.4.89 R120 è stato ricostruito deterministicamente su due host. Ventuno casi parser, cinque regressioni profilo e il flusso GUI → API → motore a 44,1 kHz sono passati in laboratorio. Il candidato non è stato installato e la fixture repository non cambia le approvazioni.
- Sul t630 sono stati osservati dieci endpoint di porte radice logiche. I tre root hub non dichiarano commutazione di potenza. La corrispondenza tra prese fisiche e coppie HS/SS resta incompleta. Nessun dispositivo è stato spento e nessun effetto sonoro è stato inferito.
- Una diagnosi offline della copia esatta ha attribuito le precondizioni di boot installato nell’initrd. Il prossimo tentativo COW misurerà specificamente il mount e il passaggio a userspace. Il risultato di recupero headless fisico resta aperto.

## Quinto ciclo — prova di ripristino nel clone UEFI

- Su MATTEO il clone avviato da USB virtuale ha montato BOOT e DATA in ext4 con gli UUID dell’archivio. I marcatori nella copia differenziale mostrano gli stessi mount prima e dopo `switch_root`, oltre alla radice SquashFS con overlay. Il backing originale era in sola lettura.
- OpenRC ha raggiunto il runlevel default con i servizi Daphile di base avviati. Un secondo avvio ha confermato una risposta SSH all’interno della VM isolata. La pagina informativa e LMS non risultavano in ascolto nelle finestre del collaudo.
- Questa è evidenza di recupero **in VM**. Non certifica la selezione del supporto, il ritorno o il ripristino dello stato utente sul t630 fisico.

## Sesto ciclo — avvio automatico di Web e LMS nel clone

- Nel controllo iniziale il gestore di rete non completava la selezione dell’interfaccia. Riproducendo il gateway statico atteso dentro la rete isolata della VM, il gestore è passato a started e LMS ha risposto su HTTP senza cambi alla configurazione del guest.
- La configurazione di Lighttpd ha superato il test e il suo avvio OpenRC esplicito ha restituito la pagina informativa della versione .0895. Un successivo avvio UEFI da una copia differenziale nuova ha confermato entrambe le risposte automaticamente, dopo aver registrato Lighttpd nel runlevel default della sola copia COW.
- L’immagine archiviata e il t630 sono rimasti invariati. Non sono stati verificati riproduzione, NAS, ritorno headless o avvio fisico. Nessun aggiornamento è stato distribuito.

## Settimo ciclo — collaudo di recupero sul t630

- La variante R12 con identificatori distinti ha avviato Daphile dal supporto USB senza console. BOOT e DATA erano sulla USB, con SSD originale e supporto di backup visibili in sola lettura. Daphile Web e LMS hanno risposto.
- Il ritorno all’SSD e il ripristino dell’ordine UEFI originale dopo aver scollegato il supporto sono stati verificati. La prova non attesta un ripristino bit per bit dell’archivio canonico né la posizione di ascolto.

## Ottavo ciclo — avanzamento A07 e T02

- **A07.** Candidato offline per neutralizzare un timer LMS scaduto o consegnato due volte. 42 assert sul candidato e 42 sui controlli. Patch e rollback verificati su due alberi. Il riordino fra occorrenze duplicate a generazione invariata resta aperto. Nessuna installazione sul dispositivo.
- **T02.** Tre processi con backend ALSA null hanno contabilizzato 974.610 frame stereo ciascuno, con 13 verifiche di fixture. Il clock ha restituito timestamp coincidenti per una parte delle chiamate. Il test non misura tempi o prestazioni del DAC, non produce un p99 e non qualifica il costo dell’osservatore.
- Sul t630 l’eseguibile Squeezelite in uso coincide con il binario stock atteso. Resta da dimostrare la catena dal sorgente alla build vendor. Nessuna modifica dell’immagine o promozione di gate R22.

## Nono ciclo — hardware, riproduzione e componenti non kernel

- Tre A/B/A fisici in STOP hanno rimosso la funzione analogica Realtek da ALSA senza cambiare la topologia protetta del DAC e del loopback. Il dispositivo è rimasto in D0. Driver ripristinato, nessuna evidenza di minor consumo o differenza sonora. DAC e backup risultano già su controller USB distinti.
- Durante un brano reale a 44,1 kHz il PCM del DAC è rimasto in MMAP_INTERLEAVED stereo S32_LE. Il binario stock corrispondente contiene sia mmap begin/commit sia writei. Questo orienta T02, ma non misura contatori XRUN, latenza o payload al DAC.
- A07 su fixture: revoca prima della mutazione nel riordino fra duplicati e un solo callback con la stessa scadenza. 36 asserzioni del candidato e 14 sullo stock. Nessuna promozione nativa.
- Il backport ristretto LMS #1280, per registrare l’ultima traccia, passa 23 asserzioni offline nel laboratorio. È un candidato separato da A07 e dall’aggiornamento ALSA userspace. Nessun pacchetto aggiornato sul t630.

## Decimo ciclo — LMS #1280 su copia isolata

- Confronto A/B/A su MATTEO con LMS 9.0.3 e Squeezelite originali della .0895. Tutti i bracci hanno riprodotto naturalmente due brani sintetici fino all’ultimo. Dopo un arresto pulito e un riavvio reale dei processi, gli indici persistiti e ripristinati sono stati 0, 1, 0. Solo il backport seleziona l’ultima traccia e l’ordine della coda resta identico.
- Qualificata la selezione del brano in laboratorio, non l’autoplay, la posizione temporale o il riavvio tramite OpenRC. Nessuna modifica al t630 o ai gate A07 e T02. Prossimo gate su clone avviato con arresto e riavvio del servizio OpenRC.

## Undicesimo ciclo — riavvio nativo OpenRC di LMS e recupero RAM

- A/B/A su clone .0895 con UEFI/KVM, PID 1 OpenRC e LMS 9.0.3. Dopo `rc-service mediaserver restart` gli indici osservati sono stati 0, 1, 0. Solo il candidato #1280 ha conservato l’ultimo brano. M3U e ordine dei due brani identici.
- Nei tre bracci il gancio di arresto ha scritto su DATA lo snapshot con indice 1. Il successivo riavvio separato di `ramcache-control` ha ripristinato l’indice 1 nei tre bracci, senza un secondo riavvio di LMS. Il riavvio del solo LMS non ha invocato questo recupero.
- Nessun intervento sul t630. Non qualificati il riavvio a freddo, la ripresa al secondo esatto, lo streaming dalla cache RAM ON e la qualità sonora.

## Dodicesimo ciclo — spegnimento ordinato e avvio a freddo del clone

- A/B/A su .0895 in UEFI/KVM isolato. Tre spegnimenti nativi e nuovi avvii. L’indice in `server.prefs` prima dei nuovi servizi era 0, 1, 0. Il recupero automatico del servizio RAM ha riportato 1, 1, 1, conservando la stessa coda in STOP. Nessun riavvio di servizio o mutazione di coda nella seconda fase.
- Gli snapshot persistenti sono stati verificati con un riscontro indipendente in sola lettura. Il vantaggio già qualificato di #1280 riguarda il riavvio del solo LMS. Nessun cambiamento sul t630. Non si qualifica la perdita improvvisa di alimentazione.

## Tredicesimo ciclo — contabilità T02 MMAP e riscontro sul DAC

- Riscontro in sola lettura sul t630 in pausa. Squeezelite stock, PCM RME MMAP_INTERLEAVED stereo S32_LE a 44,1 kHz, periodo 441 frame e buffer 1.764 frame. Nessun comando di riproduzione, tuning o acquisizione USB attivati.
- Riferimento MMAP di laboratorio su MATTEO. 15 casi limite e tre processi isolati con libasound 1.2.13 esatta della .0895. Ciascuno contabilizza 974.610 frame, 3.868 commit e 552 ritorni a inizio ring. Nessun percentile al DAC e nessuna promozione dei gate A07, T02 nativo o R22.

## Quattordicesimo ciclo — loopback temporizzato e candidato LMS

- A/B/A su snd-aloop nativo della .0895 in KVM isolato. Cattura indipendente arecord e rilettura a VM spenta. 974.610 frame bit-exact per braccio, zero byte diversi. Il writer MMAP conserva periodo 441 e buffer 1.764 frame. T02 nativo e R22 non promossi.
- Sostituzione della copia per canale con una copia per blocco stereo. CPU mediana della sola routine di copia -81,65% in quattro serie appaiate. La misura del writer intero non basta per dedurre un guadagno end-to-end o sonoro.
- Payload privato Native0895-LMS1280-R1 pronto per integrazione, con rollback byte-exact e rifiuto di un preimage diverso. È una sostituzione di un solo modulo, non un'immagine intera o un'installazione sul t630.

## Quindicesimo ciclo — immagine candidata Native0895-LMS1280-R1

- ISO candidata ricomposta e avviata senza sonda in UEFI su MATTEO. Daphile Web ha restituito la .0895 attesa e LMS ha risposto come 9.0.3. Verifica post-pack su 32.263 percorsi, unico file modificato `Playlist.pm`.
- Il disco candidato parte con initrd originale e risponde come LMS 9.0.3. Su un overlay di prova separato il modulo è stato letto dal rootfs immutabile, senza iniezione. Dopo il riavvio OpenRC LMS ha conservato l’ultimo brano e l’ordine della coda.
- Immagini preservate su MATTEO. Nessuna installazione o modifica sul t630. Non qualificati installazione fisica, T02 nativo o R22.
