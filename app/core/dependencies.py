from fastapi import Depends, HTTPException, status

from app.core.security import get_current_user


def require_role(*roles: str):

    def checker(user=Depends(get_current_user)):
        if user.role.value not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

        return user

    return checker