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

- The Documents tab tracks collection status per client across MNRE Registration, Loan Documents, KSEB Submition, and Completion. Checklist state is stored with each client record.
- PostgreSQL stores client records, sessions, and uploaded document bytes. New attachments are linked to a checklist item with validated MIME type, size, and upload time. Existing attachments remain intact and unclassified until a user uploads a new, linked file; their checklist category is never guessed from the filename. Include the database in your backup plan.
- DiSun Rate and Paid to DiSun are stored as integer paise inside each client's JSON record. Legacy clients without these values load with a zero rate marked as unconfigured. Profit / loss is customer payments received minus DiSun Rate and ordinary project expenses. Expected final profit is Contract Value minus DiSun Rate and ordinary project expenses. Paid to DiSun only changes the supplier balance and is not deducted from either profit metric. Expected final profit is calculated on demand and is not stored separately.
- The previous Cloud preview uses SQLite. Its demo records and credentials are intentionally absent from this package. GitHub and Vercel deploy the code, while your database stores your records.
- Image structure validation uses pinned Pillow; PDF structure and encryption validation uses pinned pypdf. These dependencies verify decodeability and structure, not malware.

## Document schema migration

Fresh databases get the current document columns when the tables are created. Existing databases require the explicit, additive migration below before using the updated Documents tab. It adds nullable metadata columns and an index; existing document rows and file contents are preserved, and remain unclassified.

1. Back up the database and test this on an isolated database or restored copy first.
2. Set `DATABASE_URL` in the terminal for that test database.
3. Run `python disun_core.py migrate-documents`.
4. Verify the existing clients and attachments before applying the migration to any production database.

The application does not run this migration automatically. Do not point the command at production unless you have explicitly approved that operation and completed a backup.

For local testing only, set `DISUN_LOCAL_HTTP=1` and run `flask --app app run` after provisioning the database and account.

## Safe corrective deployment

No migration or deployment is automatic. Before applying this version to an existing database:

1. Confirm the deployment is being built from an approved branch and commit.
2. Back up the PostgreSQL database and test the migration against an isolated/restored copy.
3. Set `DATABASE_URL` only for the isolated or approved database, never the production database during development.
4. Run `python disun_core.py migrate-documents`.
5. Verify legacy clients and attachments remain unchanged and that the migration remains repeatable.
6. Deploy the application only after migration verification succeeds.
7. Verify login, document upload/download, mobile navigation and financial calculations with synthetic data.

Pillow and pypdf dependencies are installed from pinned versions in `requirements.txt`. Vercel build and function limits should be checked against the deployed package before enabling document uploads at production scale.
