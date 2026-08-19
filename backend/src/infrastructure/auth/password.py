from passlib.context import CryptContext

from src.domain.interfaces.auth import PasswordHasher

_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class BcryptPasswordHasher(PasswordHasher):
    def hash(self, password: str) -> str:
        return _context.hash(password)

    def verify(self, plain: str, hashed: str) -> bool:
        return _context.verify(plain, hashed)