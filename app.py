from flask import Flask, render_template, request, redirect, session
import sqlite3
import qrcode
import midtransclient
from datetime import datetime, timedelta
import os
import secrets
import smtplib
from email.mime.text import MIMEText

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'database.db')

app = Flask(__name__)
app.secret_key = "kasir123"
snap = midtransclient.Snap(
    is_production=False,
    server_key='Mid-server-HSc7yEEKh6Jzbcbr1-5mCyzI',
    client_key='Mid-client-USwWePvexzjnCfhP'
)
# ================= DATABASE =================
def init_db():

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # TABLE USER
    c.execute('''
        CREATE TABLE IF NOT EXISTS user(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT,
            password TEXT
        )
    ''')

    # Add columns if they do not exist
    try:
        c.execute('ALTER TABLE user ADD COLUMN email TEXT')
    except sqlite3.OperationalError:
        pass
    try:
        c.execute('ALTER TABLE user ADD COLUMN reset_token TEXT')
    except sqlite3.OperationalError:
        pass
    try:
        c.execute('ALTER TABLE user ADD COLUMN reset_token_expiry TEXT')
    except sqlite3.OperationalError:
        pass

    # TABLE TRANSAKSI
    c.execute('''
        CREATE TABLE IF NOT EXISTS transaksi(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tanggal TEXT,
            total INTEGER
        )
    ''')

    conn.commit()
    conn.close()

# ================= ADMIN DEFAULT =================
def create_admin():

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    user = c.execute(
        "SELECT * FROM user WHERE username=?",
        ('admin',)
    ).fetchone()

    if not user:

        c.execute(
            "INSERT INTO user(username,password,email) VALUES(?,?,?)",
            ('admin','1234','admin@warungpos.com')
        )

    conn.commit()
    conn.close()

init_db()
create_admin()

# ================= SPLASH =================
@app.route("/")
def splash():

    return render_template("loading.html")

# ================= LOGIN =================
@app.route('/login', methods=['GET','POST'])
def login():
    error = None

    if request.method == 'POST':

        identifier = request.form['username']  # Bisa berupa username atau email
        password = request.form['password']

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()

        user = c.execute(
            "SELECT * FROM user WHERE (username=? OR email=?) AND password=?",
            (identifier, identifier, password)
        ).fetchone()

        conn.close()

        if user:
            # user[1] adalah username
            session['user'] = user[1]
            return redirect('/home')
        else:
            error = "Username/Email atau password salah!"

    return render_template('login.html', error=error)

# ================= REGISTER =================
@app.route('/register', methods=['GET','POST'])
def register():
    error = None

    if request.method == 'POST':

        username = request.form['username']
        email = request.form['email']
        password = request.form['password']

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()

        # Cek jika username atau email sudah terdaftar
        existing_user = c.execute(
            "SELECT * FROM user WHERE username=? OR email=?",
            (username, email)
        ).fetchone()

        if existing_user:
            error = "Username atau Email sudah terdaftar!"
            conn.close()
        else:
            c.execute(
                "INSERT INTO user(username,email,password) VALUES(?,?,?)",
                (username,email,password)
            )
            conn.commit()
            conn.close()
            return redirect('/login')

    return render_template('register.html', error=error)

# ================= SMTP CONFIGURATION =================
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
SMTP_EMAIL = "your-email@gmail.com"  # Ganti dengan email pengirim Anda
SMTP_PASSWORD = "your-app-password"  # Ganti dengan password aplikasi Google/Gmail Anda

def send_reset_email(to_email, reset_link):
    subject = "Reset Password WarungPOS"
    body = f"""Halo,

Kami menerima permintaan untuk mengatur ulang password akun WarungPOS Anda.
Silakan klik link di bawah ini untuk mengatur ulang password Anda:

{reset_link}

Link ini berlaku selama 1 jam. Jika Anda tidak merasa melakukan permintaan ini, abaikan saja email ini.

Salam,
Tim WarungPOS"""

    msg = MIMEText(body)
    msg['Subject'] = subject
    msg['From'] = SMTP_EMAIL
    msg['To'] = to_email

    try:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_EMAIL, SMTP_PASSWORD)
            server.sendmail(SMTP_EMAIL, to_email, msg.as_string())
        return True
    except Exception as e:
        print(f"[ERROR SMTP] Gagal mengirim email: {e}")
        return False

# ================= LUPA PASSWORD =================
@app.route('/forgot-password', methods=['GET','POST'])
def forgot_password():
    message = None
    error = None

    if request.method == 'POST':
        email = request.form['email']

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()

        user = c.execute(
            "SELECT * FROM user WHERE email=?",
            (email,)
        ).fetchone()

        if user:
            token = secrets.token_hex(16)
            expiry = (datetime.now() + timedelta(hours=1)).isoformat()

            c.execute(
                "UPDATE user SET reset_token=?, reset_token_expiry=? WHERE email=?",
                (token, expiry, email)
            )
            conn.commit()
            conn.close()

            reset_link = f"http://127.0.0.1:5000/reset-password/{token}"
            
            # Print link reset ke CMD untuk memudahkan pengujian lokal
            print("="*60)
            print(f"DEVELOPER TEST RESET LINK: {reset_link}")
            print("="*60)

            success = send_reset_email(email, reset_link)
            if success:
                message = "Link reset password telah dikirim ke email Anda!"
            else:
                message = f"Link reset berhasil dibuat. (SMTP belum dikonfigurasi dengan benar. Silakan gunakan link pengujian ini: {reset_link})"
        else:
            conn.close()
            error = "Email tidak terdaftar!"

    return render_template('forgot_password.html', message=message, error=error)

# ================= RESET PASSWORD =================
@app.route('/reset-password/<token>', methods=['GET','POST'])
def reset_password(token):
    error = None

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    user = c.execute(
        "SELECT * FROM user WHERE reset_token=?",
        (token,)
    ).fetchone()

    if not user:
        conn.close()
        return "<h3>Token tidak valid atau kedaluwarsa.</h3><br><a href='/login'>Kembali ke Login</a>"

    # Cek expiry token (kolom indeks 5 adalah reset_token_expiry)
    expiry_str = user[5]
    if expiry_str:
        expiry = datetime.fromisoformat(expiry_str)
        if datetime.now() > expiry:
            conn.close()
            return "<h3>Token telah kedaluwarsa. Silakan minta link baru.</h3><br><a href='/forgot-password'>Lupa Password</a>"

    if request.method == 'POST':
        password = request.form['password']

        c.execute(
            "UPDATE user SET password=?, reset_token=NULL, reset_token_expiry=NULL WHERE reset_token=?",
            (password, token)
        )
        conn.commit()
        conn.close()
        return "<h3>Password berhasil diubah!</h3><br><a href='/login'>Login Sekarang</a>"

    conn.close()
    return render_template('reset_password.html', token=token)

# ================= LOGOUT =================
@app.route('/logout')
def logout():

    session.clear()
    return redirect('/login')

# ================= MENU =================
MENU = [

{
    "nama":"Nasi Goreng",
    "harga":15000,
    "gambar":"Nasigoreng.jpg",
    "kategori":"makanan"
},

{
    "nama":"Mie Goreng",
    "harga":12000,
    "gambar":"Miegoreng.jpg",
    "kategori":"makanan"
},

{
    "nama":"Ayam Geprek",
    "harga":12000,
    "gambar":"Ayamgeprek.jpg",
    "kategori":"makanan"
},

{
    "nama":"Ayam Bakar",
    "harga":18000,
    "gambar":"Ayambakar.jpg",
    "kategori":"makanan"
},

{
    "nama":"Ayam Penyet",
    "harga":18000,
    "gambar":"Ayampenyet.jpg",
    "kategori":"makanan"
},

{
    "nama":"Bakso",
    "harga":13000,
    "gambar":"Bakso.jpg",
    "kategori":"makanan"
},

{
    "nama":"Burger",
    "harga":17000,
    "gambar":"Burger.jpg",
    "kategori":"makanan"
},

{
    "nama":"Dimsum Mentai",
    "harga":15000,
    "gambar":"Dimsummentai.jpg",
    "kategori":"snack"
},

{
    "nama":"Es Kopi",
    "harga":10000,
    "gambar":"Eskopi.jpg",
    "kategori":"minuman"
},

{
    "nama":"Es Teh",
    "harga":5000,
    "gambar":"Esteh.jpg",
    "kategori":"minuman"
},

{
    "nama":"Kentang Goreng",
    "harga":12000,
    "gambar":"Kentanggoreng.jpg",
    "kategori":"snack"
},

{
    "nama":"Lele Goreng",
    "harga":15000,
    "gambar":"lelegoreng.jpg",
    "kategori":"makanan"
},

{
    "nama":"Matcha Latte",
    "harga":16000,
    "gambar":"matchalatte.jpg",
    "kategori":"minuman"
},

{
    "nama":"Spaghetti",
    "harga":16000,
    "gambar":"spaghetti.webp",
    "kategori":"makanan"
},

{
    "nama":"Thai Tea",
    "harga":12000,
    "gambar":"thaitea.jpg",
    "kategori":"minuman"
},

]

# ================= HOME / KASIR =================
@app.route('/home', methods=['GET','POST'])
def index():

    if 'user' not in session:
        return redirect('/login')

    # ================= AMBIL RIWAYAT =================
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    c = conn.cursor()

    c.execute("""
        SELECT * FROM transaksi
        ORDER BY id DESC
        LIMIT 5
    """)

    riwayat = c.fetchall()

    conn.close()

    # ================= PROSES TRANSAKSI =================
    if request.method == 'POST':

        names = request.form.getlist('nama')
        prices = request.form.getlist('harga')
        qtys = request.form.getlist('qty')

        bayar = int(request.form['bayar'])

        total = 0
        items = []

        for i in range(len(names)):

            qty = int(qtys[i]) if qtys[i] else 0
            harga = int(prices[i])

            subtotal = harga * qty
            total += subtotal

            if qty > 0:

                items.append({
                    'nama': names[i],
                    'qty': qty,
                    'harga': harga,
                    'subtotal': subtotal
                })

        kembalian = bayar - total

        # ================= SIMPAN TRANSAKSI =================
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()

        tanggal = datetime.now().strftime("%d-%m-%Y %H:%M")

        c.execute(
            "INSERT INTO transaksi(tanggal,total) VALUES(?,?)",
            (tanggal,total)
        )

        transaksi_id = c.lastrowid

        conn.commit()
        conn.close()

        # ================= QRIS =================
        import os
        img = qrcode.make(f"TOTAL BAYAR Rp {total}")
        qr_path = os.path.join(app.static_folder, 'qr.png')
        img.save(qr_path)

        # ================= STRUK =================
        return render_template(
            'struk.html',
            items=items,
            total=total,
            bayar=bayar,
            kembalian=kembalian,
            tanggal=tanggal,
            transaksi_id=transaksi_id
        )

    # ================= TAMPIL HOME =================
    return render_template(
        'index.html',
        menu=MENU,
        riwayat=riwayat
    )

# ================= RIWAYAT =================
@app.route('/riwayat')
def riwayat():

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    c = conn.cursor()

    data = c.execute(
        "SELECT * FROM transaksi ORDER BY id DESC"
    ).fetchall()

    conn.close()

    return render_template(
        'riwayat.html',
        data=data
    )

# ================= LIHAT STRUK =================
@app.route('/lihat_struk/<int:id>')
def lihat_struk(id):

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    data = c.execute(
        "SELECT * FROM transaksi WHERE id=?",
        (id,)
    ).fetchone()

    conn.close()

    return render_template(
        'lihat_struk.html',
        data=data
    )



# ================= STRUK =================
@app.route('/struk')
def struk():

    return render_template('struk.html')

@app.route('/bayar-qris/')
@app.route('/bayar-qris/<int:total>')
def bayar_qris(total=0):
    if not total or total <= 0:
        return redirect('/home')

    param = {
        "transaction_details": { 
            "order_id": f"ORDER-{datetime.now().timestamp()}",
            "gross_amount": total
        },
        "callbacks": {
            "finish": "http://127.0.0.1:5000/home",
            "unfinish": "http://127.0.0.1:5000/home",
            "error": "http://127.0.0.1:5000/home"
        }
    }

    try:
        transaksi = snap.create_transaction(param)
        return redirect(transaksi['redirect_url'])
    except Exception as e:
        return f"<h3>Gagal menyambung ke Midtrans:</h3><p>{str(e)}</p><br><a href='/home'>Kembali ke Menu</a>"

# ================= RUN =================
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)