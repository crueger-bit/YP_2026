import hashlib
import hmac
import bcrypt


def make_hash(password):
    if len(password) < 6:
        raise ValueError('Пароль должен содержать минимум 6 символов')
    encoded = password.encode('utf-8')
    if len(encoded) > 72:
        raise ValueError('Пароль должен занимать не больше 72 байт')
    return bcrypt.hashpw(encoded, bcrypt.gensalt()).decode('ascii')


def check_password(password, password_hash):
    try:
        if password_hash.startswith(('$2a$', '$2b$', '$2y$')):
            return bcrypt.checkpw(password.encode('utf-8'), password_hash.encode('ascii'))
        algorithm, count, salt, digest = password_hash.split('$')
        if algorithm != 'pbkdf2_sha256' or not 1 <= int(count) <= 5000000:
            return False
        actual = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), int(count))
        return hmac.compare_digest(actual.hex(), digest)
    except (ValueError, TypeError, AttributeError):
        return False


def authenticate(store, login, password):
    with store.connect() as conn:
        row = conn.execute('''SELECT u.user_id,u.employee_id,e.full_name,r.name,u.password_hash,
                                   u.is_blocked,e.is_active
                FROM users u JOIN employees e ON e.employee_id=u.employee_id
                JOIN roles r ON r.role_id=u.role_id WHERE u.login=%s''',
                (login.strip(),)).fetchone()
    if not row or row[5] or not row[6] or not check_password(password,row[4]):
        return None
    return {'id':row[0],'employee_id':row[1],'name':row[2],'role':row[3]}
