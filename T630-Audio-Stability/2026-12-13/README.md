# Daphile su HP t630 con RME · 13 dicembre 2026

Il sistema fisico usa la base C142 con gli aggiornamenti C146 e C150 e il profilo RME esistente. C152 è un’immagine candidata per il ripristino. Ha superato due avvii virtuali isolati, BIOS e UEFI. Il collaudo a freddo C151 riguarda l’SSD operativo.

## Differenze e prerequisiti

I file patch richiedono le rispettive basi. Lavorare su copie offline, verificare gli hash e usare prima `git apply --check`. Conservare i terminatori di riga delle patch. Mancano intenzionalmente le immagini e le impostazioni del proprietario. Il materiale qui pubblicato non è un installatore.

| File | Scopo e base |
| --- | --- |
| RME.patch | Da 0.5.26 a 0.5.28, modifiche dell’interfaccia, controlli di importazione e interrogazione dello stato. Applicare alla radice dell’archivio estratto. |
| CamillaDSP.patch | Da 0.4.123 a 0.4.124-LAB, controlli di importazione e versione. Stessa procedura. |
| cpufreq.patch | Impostazione di 1.200.000 kHz per il modello t630. |
| policy.patch | Delta dalla policy C33 di base alla candidata C152. Thread di uscita diretto verificato, FIFO 45 sulle CPU 0–1. La policy richiede versione e impronta coerenti nel servizio di avvio. Non applicarla separatamente alla C142. |
| C146.patch | Modulo FullTextSearch di LMS. Applicare da opt/mediaserver sulla versione di partenza indicata in verified152.json. |
| native-idle.conf | File OpenRC etc/conf.d/daphile-rme-native-idle per il riarmo se spacd è abilitato. |
| spacd.patch | Arresto OpenRC con secondo TERM condizionale. |
| build152.py | Ricetta di derivazione da SquashFS, strumenti C142 e supporto seed già verificati. Richiede Linux e gli ingressi locali del progetto. |
| verified152.json | Impronte dei file modificati e riscontro di lettura dell’ISO, 32.290 elementi. |
| usb_card.py e test_usb_card.py | Diagnostica di sola lettura ALSA e sysfs. Test sintetico con Python 3.10+ su Linux, due casi positivi e cinque negativi. Non autentica da sola il singolo DAC. |

I due delta dei moduli sono stati riapplicati in copie di prova con conversione automatica dei terminatori di riga disabilitata. Gli otto file ricostruiti coincidono byte per byte con le versioni di destinazione.

## Risultati

* C140. Il valore mediano dei p99 di attesa del thread è passato da 120 a 17 µs. IRQ xHCI sulla CPU 1. Il dato misura lo scheduling. Il kernel resta 6.12.117-rt23.
* C146. Nel profilo RME, DOPDELAY a 100 ms ha preservato i frame in 16 transizioni automatiche protette da DoP a PCM. Il parametro è specifico della scheda e rimane fuori dalla configurazione generica.
* C147 e C148. Estratti attenuati per 23 minuti e riproduzione diretta da LMS per almeno 21 minuti e 32,73 secondi. Il confronto diretto dei campioni nella seconda prova copre 14 finestre.
* C149. Nella replica cadenzata tutte le 300 ritrasmissioni osservate erano locali, nessuna sul collegamento SMB. L’origine dei 132 eventi storici resta indeterminata.
* C150. Riavvio isolato del servizio LMS e chiusura PCM automatica dopo 22,247 s. Un precedente tentativo aveva richiesto il recupero del servizio audio.
* C151. Un ciclo fisico di spegnimento e risveglio da SSD. Dal primo pacchetto di risveglio, prima ricerca corretta a circa 60,3 s, pagina di stato valida a 69,0 s e configurazione audio completa osservata a 83,1 s. Tutte le 87 risposte complete hanno dato i risultati attesi. Una sonda composta su 88 ha superato un limite di 4 s. La verifica iniziale presumeva erroneamente invariato il numero del bus USB. Verifica successiva riuscita sulla stessa porta e sullo stesso controller.
* C152. Stesso kernel e initrd. Due prove virtuali riuscite con 12 richieste RPC ciascuna. Resta da qualificare la candidata su hardware prima di proporre la sostituzione del sistema operativo.

Le misure non quantificano la qualità sonora. Una nuova misura della latenza dal comando PLAY al primo frame richiede riproduzione reale.
