using System.Windows;
using System.Windows.Controls;
using TravelCoreClient.Models;
using TravelCoreClient.ViewModels;

namespace TravelCoreClient
{
    public partial class ClientInfoPage : Page
    {
        private readonly ClientInfoViewModel _viewModel;

        public ClientInfoPage(int clientId)
        {
            InitializeComponent();
            _viewModel = new ClientInfoViewModel(
                clientId,
                () =>
                {
                    if (NavigationService?.CanGoBack == true)
                        NavigationService.GoBack();
                    else
                        NavigationService?.Navigate(new ClientsPage());
                },
                booking => BookingWorkflowNavigation.Open(NavigationService, booking),
                booking => NavigationService?.Navigate(
                    new AddBookingPage(booking, readOnly: true)),
                bookingId => MessageBox.Show(
                    $"Отменить бронирование №{bookingId}?",
                    "Подтверждение отмены",
                    MessageBoxButton.YesNo,
                    MessageBoxImage.Question) == MessageBoxResult.Yes);
            DataContext = _viewModel;
        }

        private async void Page_Loaded(object sender, RoutedEventArgs e) =>
            await _viewModel.LoadCommand.ExecuteAsync(null);
    }
}
