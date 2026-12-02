A07 Transition Trace Analyzer R1

CONTRATTO

Due file, una sola acquisizione. La traccia e' testo UTF-8 ftrace salvato con
prefisso comm-TID [CPU] flags secondi.frazione: evento: corpo, come nel parser
inputs/analyze_engine_idle20_r1.py. Sono ammesse da 1 a 9 cifre frazionarie.
L'analizzatore conserva i timestamp dei marker in ns interi e il numero
originale di cifre, oltre alle precisioni presenti in tutte le righe. Gli
zeri di riempimento non aumentano la risoluzione. Non si riordinano le righe.

Il futuro acquisitore deve aprire un'unica acquisizione con clock comune
ordinabile su tutte le CPU interessate, prima del warmup, e tenerla attiva
fino al termine del terzo steady, inclusi entrambi i cambi diretti senza
stop intermedio. Deve acquisire snd_pcm/xrun e snd_pcm/darc_xrun_transition
per tutto il periodo e preservare l'ordine originale, senza filtrare o
concatenare segmenti dopo l'acquisizione. Le sole righe evento ammesse sono
tracing_mark_write, xrun e darc_xrun_transition (nomi ftrace non qualificati).
Gli XRUN sono conteggi di righe di quella traccia, non attribuzioni DAC/loop
e non una stima del numero di guasti unici.

Ogni marker e' un evento tracing_mark_write con corpo A07 <capture_id> <nome>.
I sette nomi devono comparire una sola volta nell'ordine qui indicato e avere
timestamp strettamente crescenti. Ogni riga della tabella copre [inizio, fine).

  Fase       Inizio          Fine            Semantica del marker iniziale
  warmup     WARMUP_BEGIN    STEADY_1_BEGIN   inizio warmup a 44100
  steady_1   STEADY_1_BEGIN  CHANGE_1_BEGIN   postcondizione steady a 44100
  change_1   CHANGE_1_BEGIN  STEADY_2_BEGIN   prima di avviare 44100 -> 48000
  steady_2   STEADY_2_BEGIN  CHANGE_2_BEGIN   postcondizione steady a 48000
  change_2   CHANGE_2_BEGIN  STEADY_3_BEGIN   prima di avviare 48000 -> 44100
  steady_3   STEADY_3_BEGIN  STEADY_3_END     postcondizione steady a 44100

STEADY_3_END chiude la misura prima di uscire dallo steady. Il futuro
acquisitore deve verificare la sorgente, la frequenza e l'endpoint attivi
quando dichiara lo steady, confermarli durante la finestra secondo il suo
contratto operativo e verificare che i cambi siano diretti. La risposta
positiva a un comando non e' una postcondizione. Warmup e steady non si
sommano. I cambi iniziano ai confini dello steady precedente e terminano
quando inizia il nuovo steady. Non sono ammessi altri marker in R1.
Un evento al timestamp di un confine appartiene alla fase successiva
indipendentemente dall'ordine delle righe a pari timestamp. Gli eventi prima
del warmup o a partire da STEADY_3_END sono riportati a parte. A pari tick
questa e' una convenzione di conteggio, non una prova dell'ordine fisico.

Preservare l'header nativo "# entries-in-buffer/entries-written: N/M"
(seguito facoltativamente da "#P:K"). N, M e tutte le righe evento lette,
marker inclusi, devono coincidere. Sono ammesse le altre righe di commento
dell'header, non commenti intermedi. Solo dopo un export completo con i
contatori finali rilevati senza reset, l'acquisitore aggiunge la riga finale
"# A07_END <capture_id>" terminata da newline, poi lega al manifest lunghezza
e SHA-256 dei byte esatti, trailer incluso. Header e trailer sono obbligatori.

Manifest JSON (esempio strutturale, valori trace.bytes e trace.sha256 da
sostituire con quelli effettivi dell'export):

  {
    "schema": "a07-transition-manifest-r1",
    "capture_id": "trial-a",
    "expected_rates_hz": [44100, 48000, 44100],
    "steady_duration_ns": {
      "nominal": 20000000000, "min": 19800000000, "max": 21000000000
    },
    "steady_identity": {
      "steady_1": {"source_id": "item-a", "rate_hz": 44100, "endpoint_id": "dac-a"},
      "steady_2": {"source_id": "item-b", "rate_hz": 48000, "endpoint_id": "dac-a"},
      "steady_3": {"source_id": "item-c", "rate_hz": 44100, "endpoint_id": "dac-a"}
    },
    "trace": {
      "bytes": 1234, "sha256": "<64 cifre esadecimali minuscole>",
      "clock": "global", "continuous": true,
      "enabled_events": ["snd_pcm/xrun", "snd_pcm/darc_xrun_transition"],
      "cpus": [0],
      "per_cpu_loss": {"0": {"overrun": 0, "commit_overrun": 0, "dropped_events": 0}}
    }
  }

capture_id usa [A-Za-z0-9_.-]+ ed e' lo stesso in tutti i record. cpus elenca
tutte le CPU comprese nella cattura anche senza righe trattenute. Le chiavi
di per_cpu_loss devono corrispondere esattamente a queste CPU, con tutti e
tre i contatori interi a zero. Il futuro acquisitore deve rilevarli per
l'intera sessione a partire da un buffer e contatori azzerati, senza reset o
letture distruttive intermedie. Una statistica assente non puo' essere
sostituita con zero. Se il formato reale o la semantica dei contatori non
corrispondono, risolvere la discrepanza in integrazione e non fabbricare dati.

Il criterio di durata e' obbligatorio per i tre steady e usa estremi inclusivi
in ns interi, con 0 < min <= nominal <= max e nominal fissato a 20 s.
Il range dell'esempio e' illustrativo e non un default. Il report rende
verificabili limiti, marker e durate misurate. L'endpoint di steady e' quello
del DAC e deve essere coerente nelle tre dichiarazioni. Il confronto delle
frequenze con expected_rates_hz e' solo un controllo di coerenza dei dati.
Le sorgenti sono identificatori forniti, anche diversi tra steady.

Campo facoltativo alsa_counters, con chiavi di fase della tabella e ruoli
dac e loop. Per esempio:

  "alsa_counters": {
    "steady_1": {
      "dac": {
        "endpoint_id": "dac-a",
        "begin": {"generation": "dac-g1", "value": 10},
        "end": {"generation": "dac-g1", "value": 10}
      },
      "loop": null
    }
  }

Una coppia dichiara campioni coerenti con i confini della fase, sullo stesso
endpoint e nella stessa generazione, senza reset o wrap e con valori interi
non negativi e monotoni. L'acquisitore deve verificare queste precondizioni.
Il DAC deve coincidere con l'endpoint degli steady. Il loop deve essere
distinto e coerente tra le fasi in cui e' osservabile. Un ruolo assente o
null e' not_observable con delta null, non zero. Se un cambio riapre lo
stream, non sottrarre generazioni diverse e fornire null. I delta DAC e
loop non sono sommati e non sostituiscono i due conteggi di traccia.

USO ED ESITI

  python -B a07_transition_trace_analyzer_r1.py --trace trace.txt --manifest manifest.json

Exit 0 emette su stdout il report JSON offline_evidence_checks_passed. Anche
conteggi nonzero sono risultati descrittivi validi. Exit 2 indica input
rifiutato, diagnostica su stderr e nessun report parziale. Un risultato
con zero XRUN richiede gli stessi controlli di un risultato con eventi.

Verifiche locali eseguite con Python 3.15.1:

  python -B -c "from pathlib import Path; files=('a07_transition_trace_analyzer_r1.py','test_a07_transition_trace_analyzer_r1.py'); [compile(Path(p).read_bytes(), p, 'exec') for p in files]; import a07_transition_trace_analyzer_r1, test_a07_transition_trace_analyzer_r1; print('syntax/import OK')"
  python -B -m unittest -v test_a07_transition_trace_analyzer_r1

Sintassi e import OK, 11 test offline passati su fixture. Le fixture
includono tre finestre da 20 s, cambi da 3 ns e 1 s e warmup da 2 s a un
offset assoluto di 10 miliardi di secondi. Nessun dispositivo e' stato usato.

LIMITI

L'analizzatore verifica la coerenza del materiale salvato, non l'acquisizione
o la verita' delle dichiarazioni. SHA-256 associa i byte al manifest, non
autentica l'origine. Non puo' provare clock comune, continuita', copertura CPU,
abilitazione eventi, sorgente, rate, endpoint, cambio diretto o ripristino
fisico. physical_qualified e physical_identity_verified sono sempre false
nei report. Prossimo passo: revisione e integrazione con l'acquisitore.
A07 resta aperto.
