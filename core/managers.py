from django.contrib.auth.base_user import BaseUserManager


class UsuarioManager(BaseUserManager):
    """Administrador personalizado para el modelo Usuario."""

    def create_user(self, usuario, password=None, **extra_fields):
        if not usuario:
            raise ValueError('El nombre de usuario es obligatorio.')
        user = self.model(usuario=usuario, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, usuario, password=None, **extra_fields):
        from .models import Rol

        if 'rol' not in extra_fields and 'rol_id' not in extra_fields:
            rol_admin = Rol.objects.filter(nombre='administrador').first()
            if not rol_admin:
                raise ValueError('No existe el rol administrador en la tabla roles.')
            extra_fields['rol'] = rol_admin
        extra_fields.setdefault('estado', 'activo')
        return self.create_user(usuario, password, **extra_fields)
