# Daphile Next Audio — strumenti di qualifica del Master Plan

Consegna del 1 dicembre 2026. Codice originale del progetto di Tino Zappala, distribuito con [licenza MIT](LICENSE).

Questo pacchetto contiene un verificatore offline delle prove preliminari di ripristino e un harness mirato di compatibilità USB UAS in macchina virtuale. Sono strumenti separati dalla snapshot del modulo 0.4.82 e conservano i byte delle versioni sottoposte a revisione.

**Consegna verificata:** gate offline con 59 test sintetici, campagna UAS R2 in VM conclusa con PASS e audit indipendente della ricevuta con 38 controlli superati. La prova fisica del candidato e i requisiti di ripristino del t630 restano aperti.

## Contenuti e ambito

| Cartella | Contenuto | Cosa verifica |
| --- | --- | --- |
| `promotion_gate/` | Verificatore, test avversariali, contratto delle prove e rapporto di revisione indipendente | Coerenza offline fra ammissione corrente, copie di backup, inventari dei byte e prova del meccanismo di ripristino. |
| `native_uas/` | Versioni R1 e R2 del probe guest, dell'orchestratore VM, dei test locali e delle relative ricevute | Oracolo di lettura sequenziale e posizionale, protocollo QMP e successiva campagna di lettura UAS con rimozione a I/O concluso e nuova enumerazione. |
| `docs/` | Risultato pubblico aggregato della campagna VM, dopo verifica | Evidenza circoscritta di compatibilità USB UAS nell'ambiente provato. |

La campagna UAS usa `CTN06` come identificatore interno nei nomi dei file e dei messaggi. Nel Master Plan il risultato riguarda **il gap funzionale USB UAS di C-TN05**. Non costituisce una misura di prestazioni del workstream C-TN06.

## Verificatore delle prove di ripristino

Il [contratto completo](promotion_gate/README.md) distingue la rehearsal del meccanismo di ripristino dalla qualifica del candidato ancora da installare. La prima può usare una release di prova già disponibile; la seconda richiede una campagna distinta sul candidato specifico.

L'esito positivo è `CONSISTENT_INPUTS_PHYSICAL_REVIEW_REQUIRED`. `authorized_to_install` e `candidate_qualified` restano `false`. Gli hash identificano i byte esaminati; l'autenticità dei riscontri fisici e l'adeguatezza dell'inventario richiedono revisione indipendente. Un successo in VM non sostituisce una prova fisica di ripristino.

La revisione ha corretto l'accettazione di boot Native non distinti, incongruenze fra il modulo dichiarato e gli asset, ambiguità fra meccanismo generico e candidato, e casi di input JSON non valido. La directory delle prove deve essere affidabile e quiescente: la protezione dai cambiamenti ordinari del filesystem non pretende di resistere a un amministratore ostile.

Il verificatore è autonomo e usa la libreria standard Python. I test sintetici usano date e identità inventate e non sono ricevute di hardware reale.

La versione finale ha superato **59 test sintetici**. La revisione indipendente ha eseguito l'intera suite precedente di 58 casi e, dopo l'ultima correzione circoscritta al rapporto di errore dell'indice, il nuovo test mirato. Il [rapporto di qualifica](promotion_gate/QUALIFICATION_REPORT.json) conserva separatamente le due verifiche, i tempi osservati e gli hash dei sorgenti.

## Qualifica USB UAS: prove locali e campagna VM

I **nove test locali R1** verificano letture esatte, rifiuto di dati corrotti o incompleti, ordine asincrono degli eventi QMP, identità del dispositivo rimosso e correlazione dei messaggi seriali. La suite **R2 comprende tredici test**, aggiungendo i casi del collegamento esplicito del bridge UAS dopo la creazione della LUN. Per QMP entrambe usano un peer in memoria. Le ricevute [R1](native_uas/SELFTEST_RESULT_R1.json) e [R2](native_uas/SELFTEST_RESULT_R2.json) mantengono esplicitamente lo stato `NOT_VM_QUALIFIED` del momento in cui furono prodotte. Non vengono riscritte per rappresentare un'esecuzione VM successiva, e i due conteggi non sono sommati come test indipendenti.

L'esecuzione VM R1 ha raggiunto `READY`, poi è terminata con timeout in attesa di `FIRST_PASS`, exit code 1. La VM creata dal tentativo è stata arrestata dal percorso di pulizia; non è dichiarato uno spegnimento normale. **R1 non ha qualificato UAS.** La R2 modifica il protocollo host: verifica `attached=false`, crea la LUN, imposta `attached=true` e verifica il nuovo valore prima di attendere il guest. Conserva i controlli di identità e aggiunge diagnostica limitata alla VM e margini temporali coerenti.

Il probe della campagna VM è progettato per un supporto sintetico da **56 MiB**, presentato in sola lettura. Controlla il binding effettivo del driver `uas`, esegue una lettura completa sequenziale e letture posizionali con quattro thread, attende la rimozione a letture concluse, verifica una nuova generazione di enumerazione USB e ripete i confronti. Gli oracoli sono hash del contenuto sintetico completo e dei blocchi da 64 KiB.

La **campagna VM R2 è terminata con PASS**, exit code 0 e spegnimento normale, su QEMU 8.2.2. In entrambe le enumerazioni il dispositivo è risultato associato a `uas`, protocollo USB `0x62`, con supporto in sola lettura. Sono stati verificati 56 MiB sequenziali e 56 MiB posizionali per fase, con 896 letture posizionali da 64 KiB e nessuna discordanza riportata. Il totale è **224 MiB restituiti e confrontati dalle API di lettura**, su 56 MiB di contenuto sintetico unico: non è una cattura dei byte transitati sul bus USB e può comprendere letture servite dalla cache.

Il codice host verificato tramite hash ha confermato la nuova enumerazione USB e, prima di emettere PASS, gli hash invariati della fixture di origine, del backing della VM, delle variabili firmware di origine e del supporto sintetico. L'audit indipendente ha superato **38 controlli** sulla ricevuta e sui sorgenti fissati tramite hash, ricostruendo anche il pattern sintetico atteso. Il controllo degli input conservati si basa sulle verifiche dell'orchestratore registrate nella ricevuta; l'audit non ha eseguito un nuovo calcolo degli hash remoti.

L'identità SCSI è stata verificata integralmente: pagina VPD di 26 byte con 22 byte di seriale, senza abbreviazioni o modifiche al seriale sintetico. I riscontri R1 e R2, l'hash della ricevuta e l'hash dell'audit sono separati in [NATIVE083_UAS_VM_AGGREGATE_R1.json](docs/NATIVE083_UAS_VM_AGGREGATE_R1.json). I test locali, l'esecuzione della VM e la revisione offline mantengono ciascuno il proprio ambito.

## Dipendenze e riproducibilità

Le suite locali possono essere rieseguite dalla radice estratta, senza avviare una VM:

```bash
python3 -B -m unittest discover -s promotion_gate/tests -v
python3 -B -m unittest discover -s native_uas -p 'test_native083_uas_probe_r1.py' -v
python3 -B -m unittest discover -s native_uas -p 'test_native083_uas_probe_r2.py' -v
```

Il gate richiede Python 3.10 o successivo; il codice host UAS usa anche `hashlib.file_digest` e richiede Python 3.11 o successivo. I percorsi di laboratorio nel codice host sono quelli del progetto. Il suo lancio non è una procedura generica di reinstallazione e non è autonomo con i soli file di questa consegna.

La campagna VM richiede dipendenze **non incluse**:

- Fixture privata del disco Native già installato, variabili firmware e ricevute pregresse di build e dual boot, con hash fissati nel codice.
- Helper di manipolazione delle copie del disco `qualify_iso082_existing_data_reverse_vm_r7.py` e modulo di coordinamento `matteo_ctn_worker`.
- Ambiente Linux di laboratorio con QEMU, KVM, OVMF, `qemu-img`, `debugfs`, `e2fsck`, spazio libero e lock del progetto disponibili.

L'orchestratore crea una copia di lavoro e un overlay sacrificabili. Il suo avvio richiede un'opzione esplicita e una scadenza limitata. Il supporto sintetico UAS viene esposto in sola lettura; eventuale arresto forzato in caso di errore riguarda soltanto la VM creata dal processo corrente.

Questa consegna non contiene fixture di sistema, immagini ISO, eseguibili, librerie binarie, log seriali grezzi, token di esecuzione o dati musicali. Le ricevute pubbliche riportano aggregati e hash di provenienza; i file Python congelati restano identici alle versioni verificate.

## Limiti della prova UAS

La campagna riguarda lettura raw su dispositivo USB UAS sintetico emulato da QEMU. Non verifica dispositivi USB fisici, DAC, scritture, filesystem sul supporto UAS, NAS/CIFS, rimozione durante I/O in corso o prestazioni audio. I quattro thread lettori non dimostrano la profondità effettiva della coda UAS o la concorrenza dei trasferimenti sul bus. I risultati non autorizzano l'installazione della variante Native sul t630 e non chiudono i requisiti residui del Master Plan.

## Integrità

`MANIFEST.json` elenca SHA-256 e dimensione di ogni file di contenuto; `SHA256SUMS` comprende anche il manifest. Lo ZIP è prodotto con ordinamento stabile e timestamp fissi. Le ricevute delle suite conservano i propri hash dei sorgenti, così che i test rimangano associati al codice realmente verificato.
