# Pinoy Videoke 3.0 (web)

Flask web app for phone and desktop browsers, hosted on Vercel. Access-code
login, problem reports emailed to the developer, device settings.
It does not include a song player yet.

Code runs only on Vercel. Data is stored in Supabase; email goes through Resend.

## 1. Database (Supabase)
In the SQL Editor, run all of `supabase/schema.sql`, then with your own values:

```sql
insert into public.developer_settings (id, developer_email)
values (1, 'you@example.com')
on conflict (id) do update set developer_email = excluded.developer_email;

select public.add_access_code('YOUR_CODE_DIGITS', 'Family room');
```

No default code exists. Use 8 digits or more. Turn a code off (devices using it
are signed out on their next page):

```sql
update public.access_codes set is_active = false where label = 'Family room';
```

## 2. GitHub
Create an empty repository on github.com (no README), then in this folder:

```
git remote add origin https://github.com/attendance1978-wq/videoke-web.git
git push -u origin main
```

## 3. Vercel
1. vercel.com > Add New > Project > import the repository. No build settings needed.
2. Add these Environment Variables:

| Name | Value |
|---|---|
| `SUPABASE_URL` | Project URL |
| `SUPABASE_SECRET_KEY` | Secret key (`sb_secret_...`) |
| `SECRET_KEY` | Random text: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `RESEND_API_KEY` | From Resend |
| `EMAIL_FROM` | `Pinoy Videoke <reports@your-verified-domain.com>` |

3. Deploy. Every later push to `main` redeploys. After changing a variable, redeploy.

On a phone, use the browser's **Add to Home screen** to open it like an app.

## Run locally
```
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt pytest
```
Set the variables from `.env.example` in your terminal, then `python app.py`
and open http://localhost:3000. Tests: `python -m pytest`.

## Limits
- The access code is an entry screen, not per-person authentication.
- Login allows 10 tries per address and 300 in total per 10 minutes; reports 5 and 60.
