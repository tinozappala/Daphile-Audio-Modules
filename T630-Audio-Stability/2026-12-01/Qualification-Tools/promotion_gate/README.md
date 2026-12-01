# Verifica offline delle prove di promozione B08 e Native

Questo controllo rende eseguibili i criteri di coerenza delle prove necessarie al Master Plan. Non modifica Daphile, non apre connessioni, non crea backup, non esegue un preflight fisico e non installa moduli o immagini.

La sua utilità è impedire che una prova precedente, un backup di un'altra versione o un successo in VM siano usati come prova del ripristino fisico richiesto. Non misura né riduce il consumo CPU del worker. La revisione del worker 0.4.82 non ha individuato in questo intervento un nuovo difetto di runtime da correggere: parser/cache, fusione delle letture e rimozione del lock annidato ripeterebbero ipotesi già valutate.

## Stato della consegna

- Implementazione e 59 test sintetici avversariali verificati su Linux con Python 3.12.14.
- Nessuna qualificazione fisica ottenuta tramite questi test.
- Ammissione reale B08/Native ancora **NOT_READY**: il pacchetto completo delle prove fisiche correnti non è stato fornito a questo programma.
- Anche un esito positivo significa soltanto `CONSISTENT_INPUTS_PHYSICAL_REVIEW_REQUIRED`; `authorized_to_install` e `candidate_qualified` rimangono sempre `false`.

La prova fisica richiesta in questo controllo è una **rehearsal del meccanismo di ripristino**, precedente alla prima installazione del candidato. Può usare una release di prova già disponibile, diversa dal candidato che si vuole installare. Richiedere qui il candidato già installato renderebbe circolare il requisito preliminare. Per evitare equivoci, policy, ricevuta e risultato dichiarano esplicitamente `rollback-mechanism-rehearsal`. Questo esito non è una qualificazione del candidato specifico: il funzionamento e il ritorno da quel candidato richiedono una campagna distinta dopo la relativa installazione autorizzata.

## Esecuzione

Servono Python 3.10 o successivo e la libreria standard. L'esecuzione di riferimento è Linux.

```bash
python3 -B -m unittest discover -s tests -v
python3 -B promotion_gate.py --evidence-dir /percorso/alle/prove
```

Il codice di uscita è `2` se mancano prove o vi sono incoerenze. Il codice `0` segnala soltanto che gli ingressi sono coerenti e pronti per la revisione indipendente. Il programma scrive il rapporto JSON su stdout senza riportare percorsi privati o identificativi dei dispositivi nei messaggi di errore.

`--now` serve esclusivamente a riprodurre una valutazione offline con un riferimento temporale dichiarato. Non è un modo per certificare la freschezza attuale. Per una valutazione corrente va omesso e va verificata l'affidabilità dell'orologio della macchina di analisi. Il risultato include `evaluated_at_utc` e `time_source`, che distingue `system-clock` da `explicit-replay`. Se l'errore impedisce la valutazione, questi campi sono rispettivamente `null` e `not-evaluated`.

## Contratto delle prove, versione 1

La radice è una directory locale esplicita, affidabile e quiescente. L'indice predefinito è `index.json`. Tutti i riferimenti devono usare percorsi relativi alla radice, con separatore `/`; riferimenti assoluti, traversal e symlink sono rifiutati.

Ogni riferimento contiene `path`, `sha256` e `size_bytes`. Il controllo rilegge i byte e verifica lunghezza e SHA-256. I file JSON sono limitati a 4 MiB; gli altri artefatti a 4 GiB ciascuno. Vengono rifiutati chiavi JSON duplicate, valori non finiti e timestamp privi di fuso orario. Durante la lettura vengono confrontati identità, dimensione e tempi del file per rilevare modifiche concorrenti ordinarie.

L'indice contiene i campi seguenti.

| Campo | Contenuto |
| --- | --- |
| `schema` | `daphile-promotion-evidence-v1` |
| `policy` | Identità del dispositivo, baseline, candidato, tipo `B08` o `NATIVE`, limiti di freschezza |
| `admission` | Riferimento al riscontro fisico corrente |
| `candidate_manifest` | Riferimento al manifesto dei byte del candidato |
| `backup` | Riferimento alla ricevuta di backup |
| `rollback` | Riferimento alla prova fisica di ritorno |

`policy` definisce `device_id`, `candidate_kind`, `rollback_purpose: rollback-mechanism-rehearsal`, `baseline`, `candidate`, `max_admission_age_seconds` e `max_backup_age_seconds`. Per evitare esclusioni illimitate della freschezza, il primo limite deve essere compreso fra 1 e 900 secondi e il secondo fra 1 e 86.400 secondi. Questi sono limiti del controllo offline; non sostituiscono le condizioni operative specifiche della campagna.

Ogni descrizione `release` contiene `firmware`, `module_version`, `module_sha256` e `kernel`. Il digest del modulo deve identificare esattamente il pacchetto approvato. Le copie effettivamente installate e tutti gli altri file necessari al ripristino devono essere compresi nell'inventario completo degli asset; il solo archivio del modulo non dimostra l'integrità della sua installazione.

Ogni `generation` contiene `boot_id` e `worker_start`. Il secondo è l'identificativo di nascita osservato del processo, non il solo PID. Il confronto non usa un numero di thread per dedurre il ruolo di un worker.

### Riscontro corrente

La ricevuta `admission` dichiara `schema`, `scope: physical`, `device_id`, `observed_at`, `release`, `generation`, `assets`, `scan_running`, `conflicting_jobs`, `recovery_required` e `telemetry_failures`.

Scanner, lavori concorrenti, recupero pendente ed errori di telemetria devono essere esplicitamente esclusi. La versione deve coincidere con la baseline e l'osservazione deve essere recente. Non è consentito dedurre questa ricevuta da un vecchio confronto prima/dopo o da uno status che appartiene a un altro boot.

### Asset e backup

`assets` associa a ogni ruolo o percorso logico un descrittore con `sha256` e `size_bytes`. Il manifesto di backup aggiunge il `path` della copia verificabile. L'inventario deve comprendere **tutti** i file necessari al ripristino, inclusi i file installati del modulo: le etichette minime non sono una prescrizione per ridurre l'inventario a nove file.

La copertura minima obbligatoria comprende `boot_primary`, `boot_fallback`, `module`, `approvals`, `catalog`, `settings`, `profile`, `queue` e `dac_config`. Gli asset aggiuntivi sono confrontati integralmente, non ignorati. L'adeguatezza e la completezza dell'inventario richiedono revisione indipendente.

La ricevuta `backup` dichiara `schema`, `scope: physical`, `device_id`, `captured_at`, `release`, `generation`, `capture_quiescent` e il riferimento `manifest`. Quest'ultimo contiene `schema` e `assets`. Ogni copia viene letta e verificata; il suo inventario deve coincidere con gli asset del riscontro corrente. Un backup antecedente alla baseline viene rifiutato anche se il suo hash è corretto.

Il boot del backup può differire da quello corrente: un ripristino reale può attraversare più boot. L'equivalenza si dimostra con i contenuti dell'inventario e con la catena delle osservazioni, non con una falsa richiesta di boot identico.

### Candidato

`candidate_manifest` contiene `schema`, `release` e `artifacts`. Sono richiesti almeno `module` e `image`, entrambi con riferimento a byte disponibili e non vuoti. Il digest del modulo deve coincidere con quello della release candidata. Nessun binario viene incluso in questa consegna di codice.

### Prova fisica di ritorno

`rollback` dichiara `schema`, `scope: physical`, `device_id`, `purpose: rollback-mechanism-rehearsal`, `method: boot-and-data-restore`, `result: PASS`, `restored_components` e le osservazioni `before`, `trial`, `after`.

Ogni osservazione contiene `observed_at`, `release`, `generation`, `assets` e un riferimento `raw_evidence` ai byte del riscontro originale. Il ritorno deve inoltre avere `config_restored: true` e `health_verified: true`. Sono richiesti ripristini documentati di boot, modulo, approvals, catalogo, impostazioni, profilo, coda e configurazione del DAC.

La sequenza temporale deve essere crescente. Il ritorno deve appartenere a un nuovo boot rispetto alla partenza e a una generazione diversa dal trial. La fase trial di un modulo può condividere il boot iniziale quando è stata riavviata solo la relativa parte software; il controllo non inventa un terzo reboot obbligatorio. La generazione del ritorno deve poi coincidere con quella del riscontro corrente, eseguito successivamente.

Per B08 il trial deve avere effettivamente esercitato un modulo DATA diverso dalla baseline. Un semplice boot dell'immagine di fallback che continua a usare lo stesso modulo DATA non soddisfa questo criterio. Per Native il trial deve avere esercitato un'immagine primaria diversa, con un boot distinto sia da quello iniziale sia da quello di ritorno e un'osservazione diversa del firmware o del kernel in esecuzione; può mantenere lo stesso modulo. Per ogni fase il digest del modulo negli asset deve coincidere con quello della release dichiarata. In entrambi i casi release, asset e configurazione al ritorno devono corrispondere alla baseline, al backup e al riscontro corrente.

## Limiti da mantenere espliciti

Un hash prova quali byte sono stati valutati; non prova che le affermazioni contenute in quei byte siano vere. Il programma non certifica l'autenticità dei JSON né interpreta automaticamente tutti i formati dei log fisici originali. I riferimenti ai riscontri grezzi servono a rendere la revisione ripetibile, non a sostituirla.

Le fixture del test usano deliberatamente dati sintetici con date del 2000, nomi `SYNTHETIC` e release `fixture`. Alcune dichiarano `scope: physical` per esercitare il ramo positivo del validatore. Rimangono fixture: non sono ricevute reali e non vanno mai trasferite nel fascicolo di qualificazione come prove di hardware.

La directory delle prove non deve essere modificata durante la verifica. Le difese sui file non pretendono di resistere a un amministratore ostile che modifica il filesystem contemporaneamente. Il controllo non sostituisce autorizzazioni, revisioni automatiche o gate operativi esistenti, e non può essere usato per riemettere operazioni precedentemente bloccate.

Non sono stati modificati il worker 0.4.82, la cadenza 6/4/3/2 ms, le letture fresche, le condizioni di recupero, la configurazione audio o l'affinità CPU.
