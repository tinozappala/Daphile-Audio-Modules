# T630 · Checkpoint C36–C38

Daphile Next Audio fw2612050895. Aggiornamento di sorgenti e risultati, non una distribuzione binaria.

- C36R2 usa Camilla 0.4.97 con un retry limitato quando una lettura LMS incrocia una transizione STOP. La verifica della coda resta invariata. I 70 test P0–P4 sono superati.
- Stato fisico C38 con IRQ xHCI sul core 1 e T2 sui core 2–3. A 44,1 kHz, zero IRQ xHCI in STOP con LMS acceso. 176.400 frame iniziali e 352.800 finali bit-identici nella cattura USB, inclusi i limiti, zero XRUN.
- P99 aggregato 108/109/109 µs. AlsaPlayback 6–13, feeder 111–112, FileCapture 18–21 e processing 11–12 µs. Sono latenze di scheduling, non del DAC.
- R6a è una candidata LAB con avvio hardware-gated della politica IRQ. UEFI live e clone OpenRC passando per LMS 9.0.3 sono verificati. L'autoavvio R6a sul t630 fisico resta da collaudare. Nessuna installazione di R6a sullo SSD.

La patch C36 si applica al preimage 0.4.96. La politica C33 è quella misurata sul t630, mentre il nuovo launcher di fabbrica attende un broker 0.4.97 attivo e non prende il posto di un gestore esistente. Nessun dato di ascolto, file di recupero o ISO privata è pubblicato qui.
