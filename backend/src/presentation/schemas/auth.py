from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=4000)
    display_name: str | None = Field(default=None, max_length=4000)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=4000)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(max_length=4000)
    password: str = Field(min_length=8, max_length=4000)


class UserResponse(BaseModel):
    id: str
    email: str
    display_name: str | None = None
