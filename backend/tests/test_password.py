
from app.security.password import hash_password, verify_password


def test_password_hashing_and_verification():
    password = "AgentMeshSecure123!"

    hashed_password = hash_password(password)

    # Hash must not equal the original password
    assert hashed_password != password

    # Correct password must verify successfully
    assert verify_password(password, hashed_password) is True

    # Incorrect password must fail verification
    assert verify_password("WrongPassword123!", hashed_password) is False

    print("Password hashing test passed!")


if __name__ == "__main__":
    test_password_hashing_and_verification()
