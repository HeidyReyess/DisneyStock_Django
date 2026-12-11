from django.urls import path

from . import views

urlpatterns = [
    path('', views.home_view, name='home'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('prueba-admin/', views.prueba_admin_view, name='prueba_admin'),

    # Categorías (solo administrador)
    path('categorias/', views.categorias_index, name='categorias_index'),
    path('categorias/crear/', views.categorias_store, name='categorias_store'),
    path('categorias/<int:pk>/editar/', views.categorias_update, name='categorias_update'),
    path('categorias/<int:pk>/eliminar/', views.categorias_destroy, name='categorias_destroy'),

    # Productos (consulta para administrador y empleado; gestión solo administrador)
    path('productos/', views.productos_index, name='productos_index'),
    path('productos/crear/', views.productos_store, name='productos_store'),
    path('productos/<int:pk>/editar/', views.productos_update, name='productos_update'),
    path('productos/<int:pk>/toggle/', views.productos_toggle, name='productos_toggle'),
    path('productos/<int:pk>/eliminar/', views.productos_destroy, name='productos_destroy'),
]
