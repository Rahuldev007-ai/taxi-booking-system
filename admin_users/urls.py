from django.urls import path
from .views import (
    admin_users,
    admin_create_user,
    admin_edit_user,
    admin_delete_user,
    admin_user_detail,
    
    admin_drivers,
    admin_create_driver,
    admin_driver_detail,
    admin_edit_driver,
    admin_delete_driver,
    admin_approve_driver,
    admin_review_driver_change,

    admin_taxis,
    admin_taxis_live_stats,
    admin_taxi_detail,
    admin_create_taxi,
    admin_edit_taxi,
    admin_delete_taxi,
    )

urlpatterns = [
    path('users/', admin_users, name='admin_users'),
    path('users/create/', admin_create_user, name='admin_create_user'),
    path('users/<int:user_id>/', admin_user_detail, name='admin_user_detail'),
    path('users/<int:user_id>/edit/', admin_edit_user, name='admin_edit_user'),
    path('users/<int:user_id>/delete/', admin_delete_user, name='admin_delete_user'),
    
    path('drivers/', admin_drivers, name='admin_drivers'),
    path('drivers/create/', admin_create_driver, name='admin_create_driver'),
    path('drivers/<int:driver_id>/', admin_driver_detail, name='admin_driver_detail'),
    path('drivers/<int:driver_id>/edit/', admin_edit_driver, name='admin_edit_driver'),
    path('drivers/<int:driver_id>/delete/', admin_delete_driver, name='admin_delete_driver'),
    path('drivers/approve/<int:driver_id>/', admin_approve_driver, name='admin_approve_driver'),
    path('drivers/profile-request/<int:req_id>/review/', admin_review_driver_change, name='admin_review_driver_change'),

    path('taxis/', admin_taxis, name='admin_taxis'),
    path('taxis/live-stats/', admin_taxis_live_stats, name='admin_taxis_live_stats'),
    path('taxis/create/', admin_create_taxi, name='admin_create_taxi'),
    path('taxis/<int:taxi_id>/', admin_taxi_detail, name='admin_taxi_detail'),
    path('taxis/<int:taxi_id>/edit/', admin_edit_taxi, name='admin_edit_taxi'),
    path('taxis/<int:taxi_id>/delete/', admin_delete_taxi, name='admin_delete_taxi'),
    ]


