"""Erros de dominio da maquina de estados de pagamento."""


class DomainError(Exception):
    """Erro base de dominio."""


class InvalidTransitionError(DomainError):
    """Acao nao permitida para o par (metodo, status) atual."""

    def __init__(self, method: str, status: str, action: str) -> None:
        self.method = method
        self.status = status
        self.action = action
        super().__init__(f"transicao proibida: {method}/{status} -> {action}")


class DomainValidationError(DomainError):
    """Valor ou argumento viola uma invariante de dominio."""


class AmountMustBePositiveError(DomainValidationError):
    """Captura/estorno/chargeback exige valor positivo."""


class CaptureExceedsAuthorizedError(DomainValidationError):
    """Soma de capturas ultrapassa o valor autorizado."""


class RefundExceedsCapturedError(DomainValidationError):
    """Soma de estornos ultrapassa o valor capturado."""


class HoldExpiredError(DomainValidationError):
    """Pre-autorizacao/PIX expirada nao pode ser capturada."""


class NotYetExpiredError(DomainValidationError):
    """Expiracao solicitada antes do vencimento."""


class PaymentNotFoundError(DomainError):
    """Pagamento inexistente no repositorio."""


class IdempotencyConflictError(DomainError):
    """Chave de idempotencia reaproveitada com outro comando/valor."""
