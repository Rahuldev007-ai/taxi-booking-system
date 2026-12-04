from django.shortcuts import render, redirect, get_object_or_404
from .models import AdminUser
import random
from admin_users.models import Driver, Booking, User, Taxi, DriverProfileChangeRequest
from django.db.models import Q
from django.contrib import messages
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.http import JsonResponse
from django.utils import timezone
from datetime import timedelta
import json

def admin_register(request):
    if request.method == 'POST':
        full_name = request.POST.get('full_name', '').strip()
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip().lower()
        phone = request.POST.get('phone', '').strip()
        role = request.POST.get('role', 'SUPER_ADMIN')
        password = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')

        form_data = {
            'full_name': full_name,
            'username': username,
            'email': email,
            'phone': phone,
            'role': role,
        }

        if not full_name or not username or not email or not password or not confirm_password:
            return render(request, 'admin_pages/register.html', {
                'error_message': 'All required fields must be filled out.',
                'form_data': form_data
            })

        if password != confirm_password:
            return render(request, 'admin_pages/register.html', {
                'error_message': 'Passwords do not match.',
                'form_data': form_data
            })

        if AdminUser.objects.filter(username=username).exists():
            return render(request, 'admin_pages/register.html', {
                'error_message': 'Username already exists. Please choose a different username.',
                'form_data': form_data
            })

        if AdminUser.objects.filter(email=email).exists():
            return render(request, 'admin_pages/register.html', {
                'error_message': 'Email already registered. Please sign in or use another email.',
                'form_data': form_data
            })

        admin_user = AdminUser.objects.create(
            full_name=full_name,
            username=username,
            email=email,
            phone=phone,
            role=role,
            is_active=True
        )
        admin_user.set_password(password)
        admin_user.save()

        messages.success(request, 'Account created successfully! Please sign in.')
        return redirect('admin_login')

    return render(request, 'admin_pages/register.html')


def admin_login(request):
    if request.session.get('admin_user_id'):
        return redirect('admin_dashboard')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        if not username or not password:
            return render(request, 'admin_pages/login.html', {
                'error_message': 'Please enter both username and password.'
            })

        try:
            admin_user = AdminUser.objects.get(username=username)
        except AdminUser.DoesNotExist:
            return render(request, 'admin_pages/login.html', {
                'error_message': 'Invalid username or password.'
            })

        if not admin_user.is_active:
            return render(request, 'admin_pages/login.html', {
                'error_message': 'Your account has been deactivated. Contact the system administrator.'
            })

        if admin_user.check_password(password):
            request.session['admin_user_id'] = admin_user.id
            request.session['admin_full_name'] = admin_user.full_name
            request.session['admin_role'] = admin_user.role
            request.session['is_admin'] = True
            messages.success(request, f'Welcome back, {admin_user.full_name}!')
            return redirect('admin_dashboard')
        else:
            return render(request, 'admin_pages/login.html', {
                'error_message': 'Invalid username or password.'
            })

    return render(request, 'admin_pages/login.html')


def admin_logout(request):
    request.session.flush()
    messages.info(request, 'You have been logged out successfully.')
    return redirect('admin_login')


def admin_forgot_password(request):
    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()

        if not email:
            return render(request, 'admin_pages/forgot_password.html', {
                'error_message': 'Please enter your registered email address.'
            })

        try:
            admin_user = AdminUser.objects.get(email=email)
        except AdminUser.DoesNotExist:
            return render(request, 'admin_pages/forgot_password.html', {
                'error_message': 'No admin account found with that email address.'
            })

        otp = str(random.randint(100000, 999999))
        request.session['reset_otp'] = otp
        request.session['reset_email'] = email
        request.session['otp_attempts'] = 0

        print(f"\n==========================================")
        print(f" [MOCK EMAIL] Password Reset OTP for {email}")
        print(f" Your One-Time Password is: {otp}")
        print(f"==========================================\n")

        messages.info(request, f'OTP has been sent to {email}. (Development OTP: {otp})')
        return redirect('admin_verify_otp')

    return render(request, 'admin_pages/forgot_password.html')


def admin_verify_otp(request):
    reset_email = request.session.get('reset_email')
    if not reset_email:
        messages.error(request, 'Password reset session expired. Please start over.')
        return redirect('admin_forgot_password')

    stored_otp = request.session.get('reset_otp')

    if request.method == 'POST':
        entered_otp = request.POST.get('otp', '').strip()

        if not entered_otp:
            return render(request, 'admin_pages/verify_otp.html', {
                'error_message': 'Please enter the 6-digit OTP sent to your email.',
                'email': reset_email
            })

        attempts = request.session.get('otp_attempts', 0) + 1
        request.session['otp_attempts'] = attempts

        if attempts > 5:
            request.session.flush()
            messages.error(request, 'Too many failed attempts. Please request a new OTP.')
            return redirect('admin_forgot_password')

        if entered_otp == stored_otp:
            request.session['otp_verified'] = True
            messages.success(request, 'OTP verified successfully! Set your new password.')
            return redirect('admin_reset_password')
        else:
            remaining = 5 - attempts
            return render(request, 'admin_pages/verify_otp.html', {
                'error_message': f'Invalid OTP. Please check and try again. ({remaining} attempts remaining)',
                'email': reset_email
            })

    return render(request, 'admin_pages/verify_otp.html', {'email': reset_email})


def admin_reset_password(request):
    if not request.session.get('otp_verified') or not request.session.get('reset_email'):
        messages.error(request, 'Unauthorized access. Please verify your OTP first.')
        return redirect('admin_forgot_password')

    reset_email = request.session.get('reset_email')

    if request.method == 'POST':
        new_password = request.POST.get('new_password', '')
        confirm_password = request.POST.get('confirm_password', '')

        if not new_password or not confirm_password:
            return render(request, 'admin_pages/reset_password.html', {
                'error_message': 'Both password fields are required.'
            })

        if len(new_password) < 6:
            return render(request, 'admin_pages/reset_password.html', {
                'error_message': 'Password must be at least 6 characters long.'
            })

        if new_password != confirm_password:
            return render(request, 'admin_pages/reset_password.html', {
                'error_message': 'Passwords do not match. Please try again.'
            })

        try:
            admin_user = AdminUser.objects.get(email=reset_email)
            admin_user.set_password(new_password)
            admin_user.save()

            request.session.flush()
            messages.success(request, 'Password reset successful! You can now log in with your new password.')
            return redirect('admin_login')
        except AdminUser.DoesNotExist:
            messages.error(request, 'User account not found. Please try again.')
            return redirect('admin_forgot_password')

    return render(request, 'admin_pages/reset_password.html')


def _build_admin_dashboard_metrics():
    """Computes real-time KPIs and multi-chart datasets for the Admin Dashboard."""
    all_drivers = Driver.objects.all()
    all_bookings = Booking.objects.select_related('user', 'taxi', 'taxi__driver').all().order_by('-created_at', '-id')
    all_taxis = Taxi.objects.all()

    total_drivers = all_drivers.count()
    drivers_available = all_drivers.filter(status='AVAILABLE').count()
    drivers_on_trip = all_drivers.filter(status='ON_TRIP').count()
    drivers_offline = all_drivers.filter(status='OFFLINE').count()

    total_users = User.objects.count()
    total_booking = all_bookings.count()
    pending_bookings = all_bookings.filter(status__iexact='Pending').count()
    active_bookings = all_bookings.filter(
        Q(status__iexact='Approved') | Q(status__iexact='Confirmed') |
        Q(status__iexact='Picked Up') | Q(status__iexact='On Trip') |
        Q(status__iexact='Dropped Off') | Q(status__iexact='Awaiting Payment')
    ).count()
    completed_qs = all_bookings.filter(status__iexact='Completed')
    completed_bookings = completed_qs.count()
    rejected_bookings = all_bookings.filter(Q(status__iexact='Rejected') | Q(status__iexact='Cancelled')).count()

    total_revenu = round(sum(float(b.get_fare()) for b in completed_qs), 2)
    pending_approvals = DriverProfileChangeRequest.objects.filter(status='PENDING').count()

    # 1. 7-Day Revenue & Bookings Trend (Bar + Line)
    today = timezone.localdate()
    trend_labels = []
    trend_revenue = []
    trend_bookings = []
    all_bookings_list = list(all_bookings)
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        day_all = [b for b in all_bookings_list if timezone.localtime(b.date).date() == day]
        day_paid = [b for b in day_all if b.status.lower() == 'completed']
        trend_labels.append(day.strftime("%d %b"))
        trend_bookings.append(len(day_all))
        trend_revenue.append(round(sum(float(b.get_fare()) for b in day_paid), 2))

    # 2. Vehicle Class Distribution (Horizontal Bar)
    vehicle_labels = ['Sedan', 'SUV', 'Hatchback', 'Premium']
    vehicle_counts = [
        all_taxis.filter(type__iexact='SEDAN').count(),
        all_taxis.filter(type__iexact='SUV').count(),
        all_taxis.filter(type__iexact='HATCHBACK').count(),
        all_taxis.filter(type__iexact='PREMIUM').count(),
    ]

    # 3. Payment Mode Split (Pie)
    online_paid = sum(1 for b in all_bookings_list if 'online' in (b.payment_method or '').lower() or 'razorpay' in (b.payment_method or '').lower())
    cod_paid = sum(1 for b in all_bookings_list if 'cash' in (b.payment_method or '').lower() or 'cod' in (b.payment_method or '').lower())
    unpaid_count = max(0, total_booking - online_paid - cod_paid)

    # 4. Live Feed (latest 6 bookings)
    live_feed = [
        {
            'id': b.id,
            'user_name': b.user.name if b.user else 'Passenger',
            'driver_name': b.taxi.driver.name if b.taxi and b.taxi.driver else 'Unassigned',
            'taxi_number': b.taxi.number if b.taxi else '-',
            'pickup': b.get_pickup(),
            'destination': b.get_destination(),
            'fare': str(b.get_fare()),
            'status': b.status,
            'time': timezone.localtime(b.created_at).strftime("%d %b, %I:%M %p"),
        }
        for b in all_bookings_list[:6]
    ]

    return {
        'total_drivers': total_drivers,
        'drivers_available': drivers_available,
        'drivers_on_trip': drivers_on_trip,
        'drivers_offline': drivers_offline,
        'total_users': total_users,
        'total_booking': total_booking,
        'pending_bookings': pending_bookings,
        'active_bookings': active_bookings,
        'completed_bookings': completed_bookings,
        'rejected_bookings': rejected_bookings,
        'total_revenu': total_revenu,
        'pending_approvals': pending_approvals,
        'trend_labels': trend_labels,
        'trend_revenue': trend_revenue,
        'trend_bookings': trend_bookings,
        'status_counts': [pending_bookings, active_bookings, completed_bookings, rejected_bookings],
        'vehicle_labels': vehicle_labels,
        'vehicle_counts': vehicle_counts,
        'payment_counts': [online_paid, cod_paid, unpaid_count],
        'live_feed': live_feed,
    }


def admin_dashboard(request):
    if not request.session.get('admin_user_id'):
        messages.warning(request, 'Please sign in to access the admin dashboard.')
        return redirect('admin_login')

    try:
        admin_user = AdminUser.objects.get(id=request.session['admin_user_id'])
    except AdminUser.DoesNotExist:
        request.session.flush()
        return redirect('admin_login')

    recent_drivers = Driver.objects.all().order_by('-created_at', '-id')[:5]
    metrics = _build_admin_dashboard_metrics()

    return render(request, 'admin_pages/dashboard.html', {
        'admin_user': admin_user,
        'recent_drivers': recent_drivers,
        'drivers': recent_drivers,
        'admin_full_name': request.session.get('admin_full_name', admin_user.full_name),
        **metrics,
        'trend_labels_json': json.dumps(metrics['trend_labels']),
        'trend_revenue_json': json.dumps(metrics['trend_revenue']),
        'trend_bookings_json': json.dumps(metrics['trend_bookings']),
        'status_counts_json': json.dumps(metrics['status_counts']),
        'vehicle_labels_json': json.dumps(metrics['vehicle_labels']),
        'vehicle_counts_json': json.dumps(metrics['vehicle_counts']),
        'payment_counts_json': json.dumps(metrics['payment_counts']),
    })


def admin_dashboard_live_stats(request):
    """Real-time JSON endpoint for live Admin Dashboard KPIs, 4 chart types, and dispatch feed."""
    if not request.session.get('admin_user_id'):
        return JsonResponse({'success': False, 'error': 'Unauthorized'}, status=401)
    metrics = _build_admin_dashboard_metrics()
    return JsonResponse({'success': True, **metrics})


def admin_bookings(request, status_filter=None):
    """Task 58, 62, 64: Show bookings log with pagination, filters, search, and action dropdowns."""
    all_bookings = Booking.objects.select_related('user', 'taxi', 'taxi__driver').all().order_by('-created_at', '-id')
    
    # Filter by status if provided in URL or GET params
    status = (status_filter or request.GET.get('status', '')).strip().lower()
    bookings = all_bookings
    if status:
        if status in ['approved', 'confirmed']:
            bookings = bookings.filter(Q(status__iexact='Approved') | Q(status__iexact='Confirmed'))
        elif status in ['rejected', 'cancelled']:
            bookings = bookings.filter(Q(status__iexact='Rejected') | Q(status__iexact='Cancelled'))
        elif status in ['picked up', 'on trip']:
            bookings = bookings.filter(Q(status__iexact='Picked Up') | Q(status__iexact='On Trip'))
        elif status in ['dropped off', 'awaiting payment']:
            bookings = bookings.filter(Q(status__iexact='Dropped Off') | Q(status__iexact='Awaiting Payment'))
        else:
            bookings = bookings.filter(status__iexact=status)

    q = request.GET.get('q', '').strip()
    if q:
        bookings = bookings.filter(
            Q(user__name__icontains=q) |
            Q(user__mobile__icontains=q) |
            Q(taxi__number__icontains=q) |
            Q(taxi__driver__name__icontains=q) |
            Q(taxi__source__icontains=q) |
            Q(taxi__destination__icontains=q) |
            Q(pickup_location__icontains=q) |
            Q(drop_location__icontains=q) |
            Q(status__icontains=q)
        )

    pending_count = all_bookings.filter(status__iexact='Pending').count()
    approved_count = all_bookings.filter(Q(status__iexact='Approved') | Q(status__iexact='Confirmed')).count()
    rejected_count = all_bookings.filter(Q(status__iexact='Rejected') | Q(status__iexact='Cancelled')).count()
    completed_count = all_bookings.filter(status__iexact='Completed').count()
    cancelled_count = rejected_count

    total_matches = bookings.count()

    # Pagination: 8 bookings per page
    paginator = Paginator(bookings, 8)
    page_number = request.GET.get('page', 1)
    try:
        page_obj = paginator.page(page_number)
    except PageNotAnInteger:
        page_obj = paginator.page(1)
    except EmptyPage:
        page_obj = paginator.page(paginator.num_pages)

    return render(request, 'admin_pages/bookings.html', {
        'bookings': page_obj,
        'page_obj': page_obj,
        'paginator': paginator,
        'total_bookings': total_matches,
        'total_all': all_bookings.count(),
        'pending_count': pending_count,
        'approved_count': approved_count,
        'completed_count': completed_count,
        'cancelled_count': cancelled_count,
        'rejected_count': rejected_count,
        'current_status': status,
        'search_query': q,
        'admin_full_name': request.session.get('admin_full_name', 'Administrator'),
    })


def admin_delete_booking(request, booking_id):
    """Delete any booking from the admin bookings log."""
    booking = get_object_or_404(Booking, id=booking_id)
    if request.method == 'POST':
        booking_ref = f"#BK-{booking.id}"
        booking.delete()
        messages.success(request, f"Booking {booking_ref} has been deleted.")
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER')
    if next_url:
        return redirect(next_url)
    return redirect('admin_bookings')
