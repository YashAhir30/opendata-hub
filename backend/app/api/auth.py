from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.models.user import User, Role
from app.models.other import AuditLog
from app.schemas.auth import UserRegister, UserLogin, Token, UserResponse
from app.security.auth import (
    verify_password,
    get_password_hash,
    create_access_token,
    get_current_user
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

@router.post("/register", response_model=UserResponse)
def register(user_data: UserRegister, db: Session = Depends(get_db)):
    # Check if user already exists
    existing_user = db.query(User).filter(User.email == user_data.email).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )

    # Get the default REGISTERED role
    reg_role = db.query(Role).filter(Role.name == "REGISTERED").first()
    role_id = reg_role.id if reg_role else 2 # Fallback

    # Hash password
    hashed_pwd = get_password_hash(user_data.password)

    # Create user
    new_user = User(
        name=user_data.name,
        email=user_data.email,
        password_hash=hashed_pwd,
        role_id=role_id,
        is_active=True
    )
    db.add(new_user)
    db.flush()

    # Log audit event
    log = AuditLog(
        user_id=new_user.id,
        action="REGISTER",
        details=f"User {new_user.email} registered successfully."
    )
    db.add(log)
    db.commit()
    db.refresh(new_user)

    # Custom response mapping to fetch role name
    return UserResponse(
        id=new_user.id,
        name=new_user.name,
        email=new_user.email,
        role=new_user.role.name if new_user.role else "REGISTERED",
        is_active=new_user.is_active
    )

@router.post("/login", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    # Find user by email
    user = db.query(User).filter(User.email == form_data.username).first()
    if not user or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Inactive user account"
        )

    # Generate token
    access_token_expires = timedelta(days=7)
    access_token = create_access_token(
        data={"sub": user.email}, expires_delta=access_token_expires
    )

    # Log audit event
    log = AuditLog(
        user_id=user.id,
        action="LOGIN",
        details=f"User logged in."
    )
    db.add(log)
    db.commit()

    return {"access_token": access_token, "token_type": "bearer"}

@router.post("/logout")
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Log audit event
    log = AuditLog(
        user_id=user.id,
        action="LOGOUT",
        details=f"User logged out."
    )
    db.add(log)
    db.commit()
    return {"success": True, "message": "Successfully logged out"}

@router.get("/me", response_model=UserResponse)
def get_me(user: User = Depends(get_current_user)):
    return UserResponse(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role.name if user.role else "REGISTERED",
        is_active=user.is_active
    )
