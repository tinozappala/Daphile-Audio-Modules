# Daphile — controllore locale e continuità

Tino Zappala, Milano – 2026

Questo snapshot contiene strumenti di coordinamento e sviluppo offline. Non è
un firmware o un modulo audio installabile e non modifica il sistema audio.

## Obiettivo

Ridurre gli interventi del modello conservando lavoro riprendibile, prove e
confini delle operazioni. Controlli del tempo, attese, deduplicazione, preparazione
degli archivi e prompt periodici sono operazioni Python senza chiamate AI.

## Componenti

- `controller.py`: coda finita di incarichi offline. Rispetta lease e lock del
  progetto, impedisce il replay dei job registrati, limita gli avvii nelle ultime
  24 ore e conserva eventi JSONL, sessione e consumo riportato dalla CLI.
- `continuity.py`: produce uno snapshot immutabile per intervallo di 15 minuti e
  un prompt corrente verificabile mediante hash. Mantiene l'appendice operativa
  originale, senza conversioni dei byte, e gli interi temporali del checkpoint.
- `consolidate.py`: prepara solo sorgenti/documenti esplicitamente selezionati
  con hash verificati. Distingue il pacchetto pubblico dal prompt privato.
- `test_controller.py`, `test_continuity.py`: regressioni mirate.
- `config.example.json`: configurazione illustrativa, da adattare e qualificare.

## Esecuzione

Il controllore richiede Windows e un'installazione autenticata di Codex CLI.
I test decisionali e il generatore sono portabili; i processi Windows sono
contenuti in un Job Object con terminazione alla chiusura del controller.
Un bootstrap fidato attende l'assegnazione al Job prima di avviare Codex.

```text
python -B controller.py tick --config config.json
python -B controller.py checkpoint --config config.json
python -B consolidate.py --root <directory-del-controllore>
python -B -m unittest -v test_controller test_continuity
```

Il tick può essere pianificato ogni 10 minuti; il checkpoint ogni 15 minuti e il
consolidamento ogni ora. Pianificazione e accessi devono essere verificati
nell'account effettivo del task, non soltanto nel terminale interattivo.

Nel collaudo Windows del 2 dicembre 2026 il runner dei comandi Codex non ha
funzionato con logon S4U: timeout di connessione alla pipe del runner. La stessa
prova con logon Interactive è riuscita, mantenendo il contenimento dei processi
e il rifiuto delle scritture esterne al workspace. Il task CLI richiede quindi
la sessione Windows dell'utente connessa. Checkpoint e consolidamento Python
restano indipendenti e possono usare S4U.

Ogni descriptor di coda contiene un identificativo unico, input con hash,
consegna delimitata, output attesi e durata massima. La coda non è un prompt
generico di prosecuzione infinita. Un esito del modello resta da revisionare:
non prova installazione, validazione hardware o completamento del Master Plan.

## Consumo e recupero

Gli avvii CLI con autenticazione ChatGPT possono consumare la quota del piano.
La schedulazione locale non rende il modello gratuito. Gli avvii vengono
contingentati anche quando falliscono prima dell'invocazione del modello;
`usage: null` significa misura non disponibile, non consumo dimostrato nullo.

Il timer del checkpoint non è un heartbeat del modello. Il programma registra
separatamente controlli, eventi del modello, completamento osservato e progresso
verificato. Un tentativo incompleto o un controller scomparso richiede
riconciliazione; non viene rilanciato alla cieca. Ogni incarico nuovo usa una
sessione Codex distinta e riprende dallo stato persistente pertinente.

Non viene ispezionata o controllata la conversazione web ChatGPT. Le sessioni CLI
non sono nuove chat web e il programma non promette il recupero da indisponibilità
del servizio, quota esaurita o blocchi autorizzativi.

## Pubblicazione

`PUBLISH_SELECTION.json` contiene esclusivamente file già revisionati, con hash e
destinazione. Una modifica inattesa richiede una nuova selezione verificata.
`PUBLISH_PENDING.json` distingue gli aggiornamenti ancora necessari; il publisher
autenticato conserva in `PUBLISH_RECEIPTS.json` gli esiti separati di GitHub,
archivio Drive e prompt corrente Drive. Esiti incerti e aggiornamenti concorrenti
vanno riconciliati prima di ritentare.

Il pacchetto pubblico non contiene credenziali, configurazione privata, log del
modello, stato dell'hardware, prompt privati, firmware o musica. I connettori
autenticati non trasferiscono automaticamente le proprie credenziali agli script.

## Licenza

Il codice originale segue la licenza MIT del repository Daphile-Audio-Modules.
Le dipendenze esterne conservano le proprie licenze.


### Project Codex model policy
All new Codex jobs use GPT-6.2 Sol (gpt-6.2-sol), reasoning effort high. The controller enforces the central profile and ignores descriptor effort overrides. A rejected or unavailable model is a blocker, not a reason to fall back. Local polling, checkpoint generation and packaging remain model-free. Historical receipts are unchanged.

## Continuous-work policy
The controller polls every 5 minutes (one AI job at a time), max 12 rolling starts per 24 h. Exact required output names are passed to each worker. Declared verified_dependencies require a reviewed integration state. Deterministic independent MATTEO work has its own finite queue. No replay or fake work to fill idle time.
