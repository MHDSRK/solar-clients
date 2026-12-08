# DISUN Energy — GitHub and Vercel

A private client management app for solar installations. This package includes the frontend, Flask server, PostgreSQL schema setup, and Vercel configuration. It starts with an empty client directory.

## 1. Prepare PostgreSQL and the first administrator

Create a PostgreSQL database (for example, a Neon database or branch). Copy its connection URL with SSL enabled. Use a dedicated database for this app and a database role with permission to create tables. Choose a region near your Vercel Functions.

Open a terminal in the extracted project folder and install dependencies with Python 3.12:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1` instead.

Set the database URL for the terminal session (avoid typing it in shell history). In Bash:

```sh
read -rsp "PostgreSQL connection URL: " DATABASE_URL
export DATABASE_URL
printf '\n'
python disun_core.py admin admin
```

In PowerShell 7:

```powershell
$env:DATABASE_URL = Read-Host -MaskInput "PostgreSQL connection URL"
python disun_core.py admin admin
```

Enter a unique password of at least 14 characters when prompted. The command creates the tables and writes a salted password hash to PostgreSQL. Repeat the command with a different username to approve another administrator. Rerunning it for an existing username changes that account's password and revokes its sessions.

## 2. Upload to GitHub

Create a private GitHub repository. Upload the **contents** of this extracted folder at the repository root, including `.gitignore`, `.python-version`, `vercel.json`, and the `static/` directory. Keep your database URL, passwords, and any `.env` files out of GitHub.

## 3. Import into Vercel

1. In Vercel, select **Add New → Project** and import your GitHub repository.
2. Use the **Flask** preset. Keep the root directory at the repository root and leave build and output overrides unset.
3. Add **DATABASE_URL** as a sensitive environment variable scoped to **Production**, using the same PostgreSQL URL from step 1. If using a provider-managed Vercel integration with a different variable name, create the explicit `DATABASE_URL` entry.
4. Leave **DISUN_USERNAME** unset to use `admin` as the fixed default login name. Set it only if you provisioned a different default account. Leave **DISUN_LOCAL_HTTP** unset on Vercel so sessions use Secure cookies.
5. Select **Deploy**. Open the production URL and sign in. Verify that a test client remains after reload. For Vercel Preview deployments, use a separate test database and provision its own administrator.

The login page is reachable at the deployment URL. Client data, documents, and exports require an authenticated application session. You can additionally enable Vercel Deployment Protection if your plan supports it.

## Data and limits

- The Documents tab tracks collection status across Basic Documents, Bank Documents, KSEB Submission, and Photos. Its twenty active checklist items use stable keys stored with each client record.
- PostgreSQL stores client records, sessions, and uploaded document bytes. New attachments require a valid checklist item and are stored with validated MIME type, size, and upload time. Attachments from inactive or unclassified historical items remain visible until safely resolved. Include the database in your backup plan.
- Each client detail page has an authenticated XLSX export for that client only, with Information, Financials, Documents, and Transactions worksheets. It includes attachment names and counts but not attachment bytes; filenames that exceed Excel's per-cell text limit are omitted with a note, while the actual attachment count is retained. The existing bulk CSV export remains available.
- The bulk CSV export includes Address, Local body, Building No., and Ward No. alongside its existing columns and financial reporting.
- Client records support an optional KSEB Section, Start Date, and Completion Date. Dates are stored in `YYYY-MM-DD` form and displayed and exported as `DD/MM/YYYY`; legacy `endDate` values are read as Completion Date and preserved when saved.
- The static assets include square navy favicon, iOS/Android home-screen, and PWA icons. The maskable PWA icon keeps the logo within the platform safe area.
- Oversized supported gallery images are compressed to JPEG on the client while preserving their original dimensions where possible. The per-file limit remains 3 MiB; PDFs are not compressed. The deployment package ignore file excludes local environments, credentials, caches, and temporary files without removing them from the development machine.
- Upload retries skip files already confirmed successful and retry only failed or pending files. If the server stores a file but the success response is lost, the client cannot determine whether that file was saved; manually retrying that ambiguous file may create a duplicate. Identical attachments remain allowed.
- DiSun Rate and Paid to DiSun are stored as integer paise inside each client's JSON record. Legacy clients without these values load with a zero rate marked as unconfigured. Profit / loss is customer payments received minus DiSun Rate and ordinary project expenses. Expected final profit is Contract Value minus DiSun Rate and ordinary project expenses. Paid to DiSun only changes the supplier balance and is not deducted from either profit metric. Expected final profit is calculated on demand and is not stored separately.
- The previous Cloud preview uses SQLite. Its demo records and credentials are intentionally absent from this package. GitHub and Vercel deploy the code, while your database stores your records.
- Image structure validation uses pinned Pillow; PDF structure and encryption validation uses pinned pypdf. These dependencies verify decodeability and structure, not malware.

## Document schema migration

Fresh databases get the current document columns when the tables are created. Existing databases require the explicit migration before using the Documents tab. The migration adds nullable `checklist_key`, `mime_type`, and `uploaded_at` text columns, a nullable `size` bigint column, and the `(client, checklist_key)` index. It does not backfill metadata or modify existing document/customer rows. Legacy attachments remain unclassified.

The client export, historical checklist validation, and gallery image compression changes require no additional database migration.

The migration CLI does not use or fall back to the application's `DATABASE_URL`. It requires all of these variables:

- `DISUN_MIGRATION_DATABASE_URL`: connection URL for the rehearsal branch.
- `DISUN_MIGRATION_EXPECTED_ENDPOINT`: the expected Neon endpoint hostname from the Neon dashboard.
- `DISUN_MIGRATION_BLOCKED_ENDPOINTS`: comma-separated main and backup endpoint hostnames.
- `DISUN_MIGRATION_EXPECTED_DATABASE`: expected database name.

Endpoint checks normalize Neon pooled hostnames by removing the `-pooler` suffix, so pooled and direct URLs for the same branch compare as the same endpoint. Supply credentials in the URL authority; the URL must use `sslmode=verify-full`. `channel_binding` (prefer or require) and `sslrootcert` are the only optional query parameters. Other query parameters, repeated parameters, multiple hosts, and inherited libpq connection environment settings are rejected. The validated URL parameters—not the original URL—are passed to psycopg. The migration also checks the connected database/schema, requires the existing regular `docs` table, checks table ownership and schema usage, verifies current base/metadata column and index definitions, and validates the final definitions before commit.

### Isolated rehearsal

1. In Neon, verify the project and endpoint identity. Create `backup-before-docs-migration-20261208` from `main`, and leave it unchanged.
2. Create `docs-migration-rehearsal` as a separate branch from the backup. Restrict its access because a Neon branch may expose copied production data. Use synthetic records only for write tests.
3. Open a **new PowerShell 7 terminal** for the rehearsal. Do not overwrite or display the existing production terminal's `DATABASE_URL`. Each terminal has its own environment: configure every required variable again in every new terminal. Use the same verified Python 3.12 interpreter for checks, migration, and tests:

   ```powershell
   Set-Location 'E:\VSCode\solar-clients-main'
   $python = (Resolve-Path '.\.venv\Scripts\python.exe').Path
   & $python -c "import sys, flask, psycopg, PIL, pypdf; assert sys.version_info[:2] == (3,12); print(sys.executable, sys.version.split()[0], 'dependencies verified.')"
   if ($LASTEXITCODE -ne 0) { throw 'Python dependency verification failed.' }

   'PGHOST','PGHOSTADDR','PGPORT','PGDATABASE','PGUSER','PGPASSWORD','PGPASSFILE',
   'PGSERVICE','PGSERVICEFILE','PGOPTIONS','PGAPPNAME','PGCONNECT_TIMEOUT',
   'PGCLIENTENCODING','PGTARGETSESSIONATTRS','PGSSLMODE','PGREQUIRESSL',
   'PGSSLCOMPRESSION','PGSSLCERT','PGSSLKEY','PGSSLROOTCERT','PGSSLCRL',
   'PGSSLCRLDIR','PGGSSENCMODE','PGCHANNELBINDING','PGSSLNEGOTIATION',
   'PGSSLMINPROTOCOLVERSION','PGSSLMAXPROTOCOLVERSION' |
       ForEach-Object { Remove-Item "Env:$_" -ErrorAction SilentlyContinue }

   $env:DISUN_MIGRATION_DATABASE_URL = Read-Host -MaskInput "Rehearsal branch PostgreSQL URL"
   $env:DISUN_MIGRATION_EXPECTED_ENDPOINT = Read-Host "Rehearsal endpoint hostname"
   $env:DISUN_MIGRATION_BLOCKED_ENDPOINTS = Read-Host "Main and backup endpoint hostnames, comma-separated"
   $env:DISUN_MIGRATION_EXPECTED_DATABASE = "neondb"
   ```

4. Verify the configured endpoint against the expected and blocked hosts, then run the read-only identity and integrity baseline. Use a read-only `REPEATABLE READ` transaction and deterministic ordered checksums over the client records and attachment bytes; compare baseline and post-migration results automatically. Do not print row contents, document contents, IDs, or connection URLs. Run production comparisons only during a controlled write-free maintenance window to avoid false differences from legitimate concurrent updates.
5. From the project root, run the migration on that branch only:

   ```powershell
   & $python .\disun_core.py migrate-documents
   ```

6. Re-run the read-only verification in `REPEATABLE READ` and require matching client/document checksums, counts, attachment byte totals, orphan counts, and schema/index results. Run the same migration command a second time and repeat the comparison to verify repeatability.
7. Run the guarded PostgreSQL integration tests on the rehearsal branch. Do not use `main` or the backup branch for functional write tests.

`lock_timeout` is 5 seconds and `statement_timeout` is 60 seconds inside the migration transaction. These limits should be reviewed against the rehearsal's table size and index build time. The ordinary index build can block writes to `docs`; schedule rehearsal and any later approved production operation during a quiet period. Any failure in the migration transaction rolls back its DDL. Do not drop columns or indexes to reverse a successful migration. Preserve the backup branch; recovery should use a new branch restored from that backup and requires separate approval.

### PostgreSQL integration test safeguards

The integration suite never reads `DATABASE_URL`. It requires all four variables below together; partial configuration fails closed. It also requires a URL using `sslmode=verify-full` and rejects inherited libpq settings. Open a new PowerShell terminal and verify the same Python 3.12 interpreter and dependencies there; do not assume the migration terminal's environment is inherited.

- `DISUN_TEST_DATABASE_URL`
- `DISUN_TEST_DATABASE_EXPECTED_ENDPOINT`
- `DISUN_TEST_DATABASE_BLOCKED_ENDPOINTS`
- `DISUN_TEST_DATABASE_NAME`

In that new PowerShell 7 terminal, clear the same `PG*` connection overrides listed above and set every test variable explicitly. The test fixture verifies the configured endpoint and database name before creating a random `solar_test_<uuid>` schema. Setup and cleanup use schema-qualified identifiers and only create/drop that exact test schema. Tests connect with the validated parameters rather than the URL string.

```powershell
$python = (Resolve-Path '.\.venv\Scripts\python.exe').Path
& $python -c "import sys, flask, psycopg, PIL, pypdf; assert sys.version_info[:2] == (3,12); print(sys.executable, sys.version.split()[0], 'dependencies verified.')"
if ($LASTEXITCODE -ne 0) { throw 'Python dependency verification failed.' }

'PGHOST','PGHOSTADDR','PGPORT','PGDATABASE','PGUSER','PGPASSWORD','PGPASSFILE',
'PGSERVICE','PGSERVICEFILE','PGOPTIONS','PGAPPNAME','PGCONNECT_TIMEOUT',
'PGCLIENTENCODING','PGTARGETSESSIONATTRS','PGSSLMODE','PGREQUIRESSL',
'PGSSLCOMPRESSION','PGSSLCERT','PGSSLKEY','PGSSLROOTCERT','PGSSLCRL',
'PGSSLCRLDIR','PGGSSENCMODE','PGCHANNELBINDING','PGSSLNEGOTIATION',
'PGSSLMINPROTOCOLVERSION','PGSSLMAXPROTOCOLVERSION' |
    ForEach-Object { Remove-Item "Env:$_" -ErrorAction SilentlyContinue }

$env:DISUN_TEST_DATABASE_URL = Read-Host -MaskInput "Rehearsal branch PostgreSQL URL"
$env:DISUN_TEST_DATABASE_EXPECTED_ENDPOINT = Read-Host "Rehearsal endpoint hostname"
$env:DISUN_TEST_DATABASE_BLOCKED_ENDPOINTS = Read-Host "Main and backup endpoint hostnames, comma-separated"
$env:DISUN_TEST_DATABASE_NAME = "neondb"
& $python -m unittest discover -s tests -p test_database_integration.py -v
```

The test URL must use the rehearsal endpoint and the blocked list must contain the main and backup endpoints, including their branch-specific hosts. Never configure a production or backup endpoint for this suite: its temporary-schema tests create and drop database objects.

Run non-database tests with:

```powershell
& $python -m unittest discover -s tests -p test_disun_core.py -v
```

Run frontend upload and image-compression tests with:

```powershell
node --test tests/*.test.js
```

The full suite can be run after the isolated test variables are configured:

```powershell
& $python -m unittest discover -s tests -v
```

Without all required test variables, PostgreSQL integration tests are skipped; they are not counted as passed. No migration or database-backed test runs automatically.

## Safe corrective deployment

No migration or deployment is automatic. Before applying this version to an existing database:

1. Confirm the deployment is being built from an approved branch and commit.
2. Create and verify a recovery branch, then rehearse on a separate isolated branch.
3. Configure the migration-specific environment variables only in a separate rehearsal terminal.
4. Run `.\.venv\Scripts\python.exe .\disun_core.py migrate-documents` only after explicit approval and only when its guarded endpoint is the approved target.
5. Verify legacy clients and attachments remain unchanged and that the migration remains repeatable.
6. Deploy the application only after migration verification succeeds.
7. Verify login, document upload/download, mobile navigation and financial calculations with synthetic data.

Pillow and pypdf dependencies are installed from pinned versions in `requirements.txt`. Vercel build and function limits should be checked against the deployed package before enabling document uploads at production scale.
