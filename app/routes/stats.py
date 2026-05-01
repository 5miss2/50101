from flask import Blueprint, render_template, request, jsonify
from flask_login import login_required, current_user
from datetime import datetime, timedelta
from sqlalchemy import func, and_
from app import db
from app.models import User, Card, Transaction, Merchant, AccessLog, SystemLog
from app.routes.main import admin_required, merchant_required

stats = Blueprint('stats', __name__)

@stats.route('/dashboard')
@login_required
@admin_required
def dashboard():
    today = datetime.utcnow().date()
    today_start = datetime.combine(today, datetime.min.time())
    today_end = datetime.combine(today, datetime.max.time())
    
    week_ago = today - timedelta(days=7)
    month_ago = today - timedelta(days=30)
    
    stats_data = {
        'today': {
            'new_users': User.query.filter(User.created_at >= today_start).count(),
            'new_cards': Card.query.filter(Card.created_at >= today_start).count(),
            'trans_count': Transaction.query.filter(
                Transaction.created_at >= today_start,
                Transaction.type == 'consume'
            ).count(),
            'trans_amount': db.session.query(func.sum(Transaction.amount)).filter(
                Transaction.created_at >= today_start,
                Transaction.type == 'consume'
            ).scalar() or 0,
            'recharge_amount': db.session.query(func.sum(Transaction.amount)).filter(
                Transaction.created_at >= today_start,
                Transaction.type == 'recharge'
            ).scalar() or 0,
        },
        'week': {
            'trans_count': Transaction.query.filter(
                Transaction.created_at >= week_ago,
                Transaction.type == 'consume'
            ).count(),
            'trans_amount': db.session.query(func.sum(Transaction.amount)).filter(
                Transaction.created_at >= week_ago,
                Transaction.type == 'consume'
            ).scalar() or 0,
        },
        'month': {
            'trans_count': Transaction.query.filter(
                Transaction.created_at >= month_ago,
                Transaction.type == 'consume'
            ).count(),
            'trans_amount': db.session.query(func.sum(Transaction.amount)).filter(
                Transaction.created_at >= month_ago,
                Transaction.type == 'consume'
            ).scalar() or 0,
        },
        'total': {
            'users': User.query.count(),
            'active_users': User.query.filter_by(is_active=True).count(),
            'cards': Card.query.count(),
            'active_cards': Card.query.filter_by(status='active', is_lost=False).count(),
            'merchants': Merchant.query.filter_by(status='active').count(),
        }
    }
    
    return render_template('stats/dashboard.html', stats=stats_data)

@stats.route('/transactions')
@login_required
@admin_required
def transaction_stats():
    period = request.args.get('period', 'day')
    start_date = request.args.get('start_date', '')
    end_date = request.args.get('end_date', '')
    
    today = datetime.utcnow().date()
    
    if period == 'day':
        start = datetime.combine(today, datetime.min.time())
        end = datetime.combine(today, datetime.max.time())
    elif period == 'week':
        start = datetime.combine(today - timedelta(days=7), datetime.min.time())
        end = datetime.combine(today, datetime.max.time())
    elif period == 'month':
        start = datetime.combine(today - timedelta(days=30), datetime.min.time())
        end = datetime.combine(today, datetime.max.time())
    else:
        start = datetime.combine(today - timedelta(days=7), datetime.min.time())
        end = datetime.combine(today, datetime.max.time())
    
    if start_date:
        try:
            start = datetime.strptime(start_date, '%Y-%m-%d')
        except:
            pass
    if end_date:
        try:
            end = datetime.strptime(end_date, '%Y-%m-%d') + timedelta(days=1)
        except:
            pass
    
    daily_stats = db.session.query(
        func.date(Transaction.created_at).label('date'),
        func.count(Transaction.id).label('count'),
        func.sum(Transaction.amount).label('amount')
    ).filter(
        Transaction.type == 'consume',
        Transaction.created_at >= start,
        Transaction.created_at < end
    ).group_by(
        func.date(Transaction.created_at)
    ).order_by('date').all()
    
    type_stats = db.session.query(
        Transaction.type,
        func.count(Transaction.id).label('count'),
        func.sum(Transaction.amount).label('amount')
    ).filter(
        Transaction.created_at >= start,
        Transaction.created_at < end
    ).group_by(Transaction.type).all()
    
    merchant_stats = db.session.query(
        Merchant.name,
        func.count(Transaction.id).label('count'),
        func.sum(Transaction.amount).label('amount')
    ).join(
        Transaction, Merchant.id == Transaction.merchant_id
    ).filter(
        Transaction.type == 'consume',
        Transaction.created_at >= start,
        Transaction.created_at < end
    ).group_by(Merchant.id).order_by(
        func.sum(Transaction.amount).desc()
    ).limit(10).all()
    
    return render_template('stats/transactions.html', 
                           daily_stats=daily_stats,
                           type_stats=type_stats,
                           merchant_stats=merchant_stats,
                           period=period,
                           start_date=start_date,
                           end_date=end_date)

@stats.route('/users')
@login_required
@admin_required
def user_stats():
    today = datetime.utcnow().date()
    week_ago = today - timedelta(days=7)
    month_ago = today - timedelta(days=30)
    
    user_type_stats = db.session.query(
        User.user_type,
        func.count(User.id).label('count')
    ).group_by(User.user_type).all()
    
    department_stats = db.session.query(
        User.department,
        func.count(User.id).label('count')
    ).filter(
        User.department.isnot(None)
    ).group_by(User.department).order_by(
        func.count(User.id).desc()
    ).limit(15).all()
    
    daily_new_users = db.session.query(
        func.date(User.created_at).label('date'),
        func.count(User.id).label('count')
    ).filter(
        User.created_at >= month_ago
    ).group_by(
        func.date(User.created_at)
    ).order_by('date').all()
    
    card_balance_stats = {
        'zero_balance': Card.query.filter(Card.balance == 0).count(),
        'low_balance': Card.query.filter(and_(Card.balance > 0, Card.balance < 50)).count(),
        'normal_balance': Card.query.filter(and_(Card.balance >= 50, Card.balance < 500)).count(),
        'high_balance': Card.query.filter(Card.balance >= 500).count(),
    }
    
    return render_template('stats/users.html',
                           user_type_stats=user_type_stats,
                           department_stats=department_stats,
                           daily_new_users=daily_new_users,
                           card_balance_stats=card_balance_stats)

@stats.route('/access')
@login_required
@admin_required
def access_stats():
    today = datetime.utcnow().date()
    today_start = datetime.combine(today, datetime.min.time())
    today_end = datetime.combine(today, datetime.max.time())
    week_ago = today - timedelta(days=7)
    
    today_stats = {
        'total': AccessLog.query.filter(
            AccessLog.access_time >= today_start
        ).count(),
        'success': AccessLog.query.filter(
            AccessLog.access_time >= today_start,
            AccessLog.status == 'success'
        ).count(),
        'failed': AccessLog.query.filter(
            AccessLog.access_time >= today_start,
            AccessLog.status == 'failed'
        ).count(),
    }
    
    hourly_stats = db.session.query(
        func.strftime('%H', AccessLog.access_time).label('hour'),
        func.count(AccessLog.id).label('count')
    ).filter(
        AccessLog.access_time >= today_start
    ).group_by(
        func.strftime('%H', AccessLog.access_time)
    ).order_by('hour').all()
    
    door_stats = db.session.query(
        AccessDoor.name,
        func.count(AccessLog.id).label('count')
    ).join(
        AccessLog, AccessDoor.id == AccessLog.door_id
    ).filter(
        AccessLog.access_time >= week_ago
    ).group_by(AccessDoor.id).order_by(
        func.count(AccessLog.id).desc()
    ).limit(10).all()
    
    top_users = db.session.query(
        User.name,
        func.count(AccessLog.id).label('count')
    ).join(
        AccessLog, User.id == AccessLog.user_id
    ).filter(
        AccessLog.access_time >= week_ago,
        AccessLog.status == 'success'
    ).group_by(User.id).order_by(
        func.count(AccessLog.id).desc()
    ).limit(10).all()
    
    return render_template('stats/access.html',
                           today_stats=today_stats,
                           hourly_stats=hourly_stats,
                           door_stats=door_stats,
                           top_users=top_users)

@stats.route('/api/chart-data')
@login_required
@admin_required
def api_chart_data():
    chart_type = request.args.get('type', 'daily_trans')
    days = request.args.get('days', 7, type=int)
    
    today = datetime.utcnow().date()
    start_date = today - timedelta(days=days)
    
    if chart_type == 'daily_trans':
        data = db.session.query(
            func.date(Transaction.created_at).label('date'),
            func.sum(Transaction.amount).label('amount'),
            func.count(Transaction.id).label('count')
        ).filter(
            Transaction.type == 'consume',
            Transaction.created_at >= start_date
        ).group_by(
            func.date(Transaction.created_at)
        ).order_by('date').all()
        
        return jsonify({
            'labels': [str(d.date) for d in data],
            'amounts': [float(d.amount or 0) for d in data],
            'counts': [d.count for d in data]
        })
    
    elif chart_type == 'transaction_types':
        data = db.session.query(
            Transaction.type,
            func.count(Transaction.id).label('count'),
            func.sum(Transaction.amount).label('amount')
        ).filter(
            Transaction.created_at >= start_date
        ).group_by(Transaction.type).all()
        
        return jsonify({
            'labels': [d.type for d in data],
            'counts': [d.count for d in data],
            'amounts': [float(d.amount or 0) for d in data]
        })
    
    return jsonify([])
