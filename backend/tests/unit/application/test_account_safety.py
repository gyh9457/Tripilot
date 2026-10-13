import pytest

from src.domain.exceptions import InvalidCredentialsError
from tests.unit.application.test_auth_use_cases import make_uc


@pytest.mark.parametrize('operation', ['login', 'refresh', 'access'])
async def test_inactive_account_rejects_authentication(operation):
    uc = make_uc()
    user = await uc.register('a@b.com', 'password123')
    access, refresh = await uc.login(user.email, 'password123')
    user.is_active = False
    with pytest.raises(InvalidCredentialsError):
        if operation == 'login':
            await uc.login(user.email, 'password123')
        elif operation == 'refresh':
            await uc.refresh(refresh)
        else:
            await uc.get_user_from_token(access)
