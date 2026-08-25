import sys
from cryptography.fernet import Fernet

if len(sys.argv) < 2:
    print('usage: python encrypt_connection.py '
          '"host=1.2.3.4,user=atlasp,password=SECRET,port=3306,database=atlasp"')
    raise SystemExit(1)

key = Fernet.generate_key()
token = Fernet(key).encrypt(sys.argv[1].encode())

print('CONNECTION_ENCRYPTION_KEY = %s' % key.decode())
print('ENCRYPTED_CONNECTION_STRING = %s' % token.decode())
